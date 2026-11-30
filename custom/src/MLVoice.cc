#include "MLVoice.h"

#include "AppSettings.h"
#include "AudioOutput.h"
#include "SettingsManager.h"
#include "FactGroup.h"
#include "MissionItem.h"
#include "MissionManager.h"
#include "MultiVehicleManager.h"
#include "QmlObjectListModel.h"
#include "Vehicle.h"
#include "VehicleLinkManager.h"

#include <QtCore/QDir>
#include <QtCore/QDirIterator>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QLoggingCategory>
#include <QtCore/QRegularExpression>
#include <QtCore/QSet>

#include <algorithm>
#include <QtCore/QSettings>
#include <QtCore/QStandardPaths>
#include <QtCore/QUrl>
#include <QtMultimedia/QSoundEffect>

Q_LOGGING_CATEGORY(MLVoiceLog, "MobilityLab.Voice")

namespace {
const char *kGroup = "MLVoice";
constexpr int kQueueMax = 6;

// alert-centre key prefix → phrase (level decides between the two battery phrases / pair phrases)
QString phraseForAlert(const QString &key, int level)
{
    // "glost" (ACACT not receiving a vehicle's position) is not a link loss of the vehicle itself: no clip
    if (key.startsWith(QLatin1String("link"))) return QStringLiteral("link_lost");
    if (key.startsWith(QLatin1String("hdop"))) return QStringLiteral("gps_degraded");
    if (key == QLatin1String("guardoff")) return QStringLiteral("acact_off_flying");
    if (key.startsWith(QLatin1String("bat"))) return level >= 3 ? QStringLiteral("batt_crit") : QStringLiteral("batt_low");
    if (key.startsWith(QLatin1String("gps"))) return QStringLiteral("gps_bad");
    if (key.startsWith(QLatin1String("sens"))) return QStringLiteral("check_vehicle");
    if (key.startsWith(QLatin1String("avoid"))) return QStringLiteral("acact_avoid");
    if (key.startsWith(QLatin1String("lock"))) return QStringLiteral("operator_ctrl");
    if (key.startsWith(QLatin1String("pair"))) return level >= 4 ? QStringLiteral("collision_emerg") : QStringLiteral("acact_risk");
    return QString();
}
}

MLVoice::MLVoice(QObject *parent)
    : QObject(parent)
{
    _clock.start();
    QSettings s;
    s.beginGroup(QLatin1String(kGroup));
    _enabled = s.value(QStringLiteral("enabled"), true).toBool();
    _general = s.value(QStringLiteral("general"), true).toBool();
    _acact = s.value(QStringLiteral("acact"), true).toBool();
    _volume = s.value(QStringLiteral("volume"), 0.9).toDouble();
    _pack = s.value(QStringLiteral("pack"), QStringLiteral("system")).toString();
    _muteQgc = s.value(QStringLiteral("muteQgc"), true).toBool();
    _qgcMutedByUs = s.value(QStringLiteral("qgcMutedByUs"), false).toBool();
    s.endGroup();
    _loadPhrases();
    rescan();
    setPack(_pack);
    // vehicle events (telemetry the GCS received; nothing is sent)
    auto *mvm = MultiVehicleManager::instance();
    connect(mvm, &MultiVehicleManager::vehicleAdded, this, [this](Vehicle *v) {
        _attach(v);
        const int id = v->id();
        QTimer::singleShot(1500, this, [this, id]() { event(QStringLiteral("connected"), id); });
    });
    connect(mvm, &MultiVehicleManager::vehicleRemoved, this, [this](Vehicle *v) {
        const int id = v->id();
        _detach(v);
        event(QStringLiteral("disconnected"), id);
    });
    if (qEnvironmentVariableIsSet("MLGCS_VOICE_SELFTEST")) {
        // CI only: three ordinary announcements, then an emergency while the first is playing —
        // the log must show the emergency interrupting and playing before the two waiting ones
        QTimer::singleShot(8000, this, [this]() {
            qCWarning(MLVoiceLog).noquote() << "MLVOICE selftest start";
            event(QStringLiteral("mission_saved"), 0);
            event(QStringLiteral("mission_loaded"), 0);
            event(QStringLiteral("report_created"), 0);
            QTimer::singleShot(400, this, [this]() {
                alert(QStringLiteral("link1"), 4, QStringLiteral("긴급. UAV 01 통신 두절"), 1);
                event(QStringLiteral("mission_saved"), 0);      // repeat within the hold-off: must be held
            });
        });
    }
    _poll.setInterval(1000);
    connect(&_poll, &QTimer::timeout, this, &MLVoice::_pollVehicles);
    _poll.start();
    _guard.setSingleShot(true);
    connect(&_guard, &QTimer::timeout, this, [this]() {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE timeout" << _speakingId;
        _playFile();
    });
}

MLVoice::~MLVoice() = default;

void MLVoice::_loadPhrases()
{
    QFile f(QStringLiteral(":/MobilityLab/voice/phrases.json"));
    if (!f.open(QIODevice::ReadOnly)) {
        qCWarning(MLVoiceLog) << "phrases.json missing";
        return;
    }
    const QJsonArray a = QJsonDocument::fromJson(f.readAll()).object().value(QStringLiteral("phrases")).toArray();
    for (const QJsonValue &v : a) {
        const QJsonObject o = v.toObject();
        const QString id = o.value(QStringLiteral("id")).toString();
        _phrases.insert(id, Phrase{o.value(QStringLiteral("text")).toString(), o.value(QStringLiteral("level")).toInt(),
                                   o.value(QStringLiteral("group")).toString(), o.value(QStringLiteral("en")).toString()});
        if (!id.contains(QLatin1Char('@'))) {
            _phraseList.append(QVariantMap{{QStringLiteral("id"), id}, {QStringLiteral("text"), o.value(QStringLiteral("text")).toString()},
                                           {QStringLiteral("level"), o.value(QStringLiteral("level")).toInt()},
                                           {QStringLiteral("group"), o.value(QStringLiteral("group")).toString()}});
        }
    }
}

QString MLVoice::packDir() const
{
    if (qEnvironmentVariableIsSet("MLGCS_PORTABLE_DIR")) {
        return QDir(qEnvironmentVariable("MLGCS_PORTABLE_DIR")).filePath(QStringLiteral("data/VoicePacks"));
    }
    return QDir(QStandardPaths::writableLocation(QStandardPaths::AppDataLocation)).filePath(QStringLiteral("VoicePacks"));
}

void MLVoice::rescan()
{
    QStringList roots{packDir()};
    if (qEnvironmentVariableIsSet("MLGCS_VOICEPACK_DIR")) {
        roots << qEnvironmentVariable("MLGCS_VOICEPACK_DIR");
    }
    QVariantList out;
    QSet<QString> seen;
    for (const QString &r : roots) {
        const QDir d(r);
        for (const QString &sub : d.entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name)) {
            const QString dir = d.filePath(sub);
            QFile f(QDir(dir).filePath(QStringLiteral("voicepack.json")));
            if (!f.open(QIODevice::ReadOnly)) continue;
            const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
            const QString id = o.value(QStringLiteral("id")).toString(sub);
            if (seen.contains(id)) continue;
            seen.insert(id);
            out.append(QVariantMap{{QStringLiteral("id"), id}, {QStringLiteral("name"), o.value(QStringLiteral("name")).toString(id)},
                                   {QStringLiteral("note"), o.value(QStringLiteral("note")).toString()},
                                   {QStringLiteral("clips"), o.value(QStringLiteral("phrases")).toArray().size()},
                                   {QStringLiteral("path"), dir}});
        }
    }
    _packs = out;
    emit packsChanged();
}

void MLVoice::setPack(const QString &idIn)
{
    const QString id = idIn;           // a copy: idIn may be _pack itself, which is reset below
    _packPath.clear();
    _packFiles.clear();
    _pack = QStringLiteral("system");
    for (const QVariant &v : std::as_const(_packs)) {
        const QVariantMap m = v.toMap();
        if (m.value(QStringLiteral("id")).toString() != id) continue;
        const QString dir = m.value(QStringLiteral("path")).toString();
        QFile f(QDir(dir).filePath(QStringLiteral("voicepack.json")));
        if (!f.open(QIODevice::ReadOnly)) break;
        const QJsonArray a = QJsonDocument::fromJson(f.readAll()).object().value(QStringLiteral("phrases")).toArray();
        for (const QJsonValue &pv : a) {
            const QJsonObject o = pv.toObject();
            const QString file = QDir(dir).filePath(o.value(QStringLiteral("file")).toString());
            if (QFileInfo::exists(file)) {
                _packFiles.insert(o.value(QStringLiteral("id")).toString(), file);
            }
        }
        if (!_packFiles.isEmpty()) {
            _pack = id;
            _packPath = dir;
        }
        break;
    }
    qCWarning(MLVoiceLog).noquote() << "MLVOICE pack" << _pack << "clips" << _packFiles.size();
    _applyQgcMute();
    _save();
    emit settingsChanged();
}

void MLVoice::_save()
{
    QSettings s;
    s.beginGroup(QLatin1String(kGroup));
    s.setValue(QStringLiteral("enabled"), _enabled);
    s.setValue(QStringLiteral("general"), _general);
    s.setValue(QStringLiteral("acact"), _acact);
    s.setValue(QStringLiteral("volume"), _volume);
    s.setValue(QStringLiteral("pack"), _pack);
    s.setValue(QStringLiteral("muteQgc"), _muteQgc);
    s.setValue(QStringLiteral("qgcMutedByUs"), _qgcMutedByUs);
    s.endGroup();
}

void MLVoice::setMuteQgc(bool v)
{
    if (v != _muteQgc) {
        _muteQgc = v;
        _applyQgcMute();
        _save();
        emit settingsChanged();
    }
}

// QGC speaks some events itself (English, OS voice). With a voice pack those would talk over the
// clips, so they are muted while a pack is in use — the setting is put back when the pack is not.
void MLVoice::_applyQgcMute()
{
    Fact *m = SettingsManager::instance()->appSettings()->audioMuted();
    const bool want = _enabled && !_packPath.isEmpty() && _muteQgc;
    if (want && !m->rawValue().toBool()) {
        m->setRawValue(true);
        _qgcMutedByUs = true;
    } else if (!want && _qgcMutedByUs) {
        m->setRawValue(false);
        _qgcMutedByUs = false;
    }
}

void MLVoice::_attach(Vehicle *v)
{
    if (!v || _vs.contains(v)) return;
    VState st;
    st.mode = v->flightMode();
    st.flying = v->flying();
    st.armed = v->armed();
    _vs.insert(v, st);
    connect(v, &Vehicle::armedChanged, this, [this, v](bool armed) {
        if (!_vs.contains(v)) return;
        _vs[v].armed = armed;
        event(armed ? QStringLiteral("armed") : QStringLiteral("disarmed"), v->id());
    });
    connect(v, &Vehicle::flyingChanged, this, [this, v](bool flying) {
        if (!_vs.contains(v)) return;
        VState &st = _vs[v];
        if (flying && !st.flying) {
            event(QStringLiteral("takeoff"), v->id());
        } else if (!flying && st.flying) {
            if (st.reachedLast) {
                event(QStringLiteral("mission_done"), v->id());
                st.reachedLast = false;
            }
            event(QStringLiteral("landed"), v->id());
        }
        st.flying = flying;
    });
    connect(v, &Vehicle::flightModeChanged, this, [this, v](const QString &mode) {
        if (!_vs.contains(v)) return;
        VState &st = _vs[v];
        const QString prev = st.mode;
        st.mode = mode;
        const int id = v->id();
        const bool takeoffPrev = prev.compare(QStringLiteral("takeoff"), Qt::CaseInsensitive) == 0;
        if (takeoffPrev && v->flying()) event(QStringLiteral("takeoff_done"), id);
        if (prev == v->missionFlightMode() && mode != prev && st.reachedLast) {
            event(QStringLiteral("mission_done"), id);
            st.reachedLast = false;
        }
        if (mode.compare(QStringLiteral("takeoff"), Qt::CaseInsensitive) == 0) {
            event(QStringLiteral("takeoff"), id);
        } else if (mode == v->missionFlightMode()) {
            if (v->armed()) event(QStringLiteral("mission_start"), id);
        } else if (mode == v->rtlFlightMode() || (!v->smartRTLFlightMode().isEmpty() && mode == v->smartRTLFlightMode())) {
            event(QStringLiteral("rtl"), id);
        } else if (mode == v->landFlightMode()) {
            event(QStringLiteral("land"), id);
        } else if (mode == v->pauseFlightMode()) {
            if (v->armed()) event(QStringLiteral("mode_hold"), id);
        } else if (mode == v->takeControlFlightMode() || mode == v->stabilizedFlightMode()
                   || mode.compare(QStringLiteral("manual"), Qt::CaseInsensitive) == 0) {
            if (v->armed()) event(QStringLiteral("mode_manual"), id);
        }
    });
    if (MissionManager *mm = v->missionManager()) {
        connect(mm, &MissionManager::currentIndexChanged, this, [this, v, mm](int i) {
            if (!_vs.contains(v)) return;
            VState &st = _vs[v];
            const auto &items = mm->missionItems();
            const bool inMission = v->flying() && v->flightMode() == v->missionFlightMode();
            // a navigation item passed (not speed / camera commands); MAV_CMD_NAV_* are below 100
            if (inMission && i > st.index && st.index >= 1 && st.index < items.size() && items[st.index]->command() < 100) {
                event(QStringLiteral("wp_reached"), v->id());
            }
            if (inMission && !items.isEmpty() && i >= items.size() - 1) st.reachedLast = true;
            st.index = i;
        });
        connect(mm, &MissionManager::sendComplete, this, [this, v](bool error) {
            event(error ? QStringLiteral("upload_fail") : QStringLiteral("upload_ok"), v->id());
        });
    }
    connect(v->vehicleLinkManager(), &VehicleLinkManager::communicationLostChanged, this, [this, v](bool lost) {
        if (!_vs.contains(v)) return;
        VState &st = _vs[v];
        if (!lost && st.lost) event(QStringLiteral("link_back"), v->id());
        st.lost = lost;               // the loss itself is announced by the alert centre (emergency level)
    });
    connect(v, &Vehicle::textMessageReceived, this, [this, v](int, int, int severity, QString, QString) {
        // MAV_SEVERITY: 0 emergency, 1 alert, 2 critical — reported by the vehicle itself
        if (severity <= 1 && v->flying()) {
            event(QStringLiteral("anomaly"), v->id());
            event(QStringLiteral("operator_needed"), 0);
        } else if (severity <= 2) {
            event(QStringLiteral("check_vehicle"), v->id());
        }
    });
}

void MLVoice::_detach(Vehicle *v)
{
    if (!v) return;
    disconnect(v, nullptr, this, nullptr);
    if (v->missionManager()) disconnect(v->missionManager(), nullptr, this, nullptr);
    if (v->vehicleLinkManager()) disconnect(v->vehicleLinkManager(), nullptr, this, nullptr);
    _vs.remove(v);
}

void MLVoice::_pollVehicles()
{
    QmlObjectListModel *vl = MultiVehicleManager::instance()->vehicles();
    for (int i = 0; i < vl->count(); i++) {
        Vehicle *v = qobject_cast<Vehicle *>(vl->get(i));
        if (!v) continue;
        if (!_vs.contains(v)) _attach(v);
        VState &st = _vs[v];
        FactGroup *g = v->getFactGroup(QStringLiteral("gps"));
        Fact *lock = g ? g->getFact(QStringLiteral("lock")) : nullptr;
        if (!lock) continue;
        const int fix = lock->rawValue().toInt();
        if (fix >= 3 && !st.gpsOk) {
            st.gpsOk = true;
            event(QStringLiteral("gps_ok"), v->id());
        } else if (fix < 2 && st.gpsOk && !v->flying()) {
            st.gpsOk = false;          // announce again when it comes back (a loss in flight is an alert)
        }
    }
}

void MLVoice::setEnabled(bool v) { if (v != _enabled) { _enabled = v; if (!v) stop(); _applyQgcMute(); _save(); emit settingsChanged(); } }
void MLVoice::setGeneral(bool v) { if (v != _general) { _general = v; _save(); emit settingsChanged(); } }
void MLVoice::setAcact(bool v) { if (v != _acact) { _acact = v; _save(); emit settingsChanged(); } }
void MLVoice::setVolume(double v)
{
    v = std::clamp(v, 0.0, 1.0);
    if (!qFuzzyCompare(v + 1.0, _volume + 1.0)) {
        _volume = v;
        if (_fx) _fx->setVolume(static_cast<float>(_volume));
        _save();
        emit settingsChanged();
    }
}
void MLVoice::setDemo(bool v)
{
    if (v != _demo) {
        _demo = v;
        if (!v) _demoEnded.start();
        emit demoChanged();
    }
}

QString MLVoice::_clip(const QString &id, int sysid) const
{
    if (sysid > 0) {
        const QString k = id + QLatin1Char('@') + QString::number(sysid);
        if (_packFiles.contains(k)) return _packFiles.value(k);
    }
    return _packFiles.value(id);
}

void MLVoice::event(const QString &id, int sysid)
{
    const Phrase p = _phrases.value(id);
    if (!_enabled || p.text.isEmpty()) return;
    if (p.group == QLatin1String("general") && !_general) return;
    if (p.group == QLatin1String("acact") && !_acact) return;
    _enqueue(id, sysid, p.level, QString(), false);
}

void MLVoice::alert(const QString &key, int level, const QString &text, int sysid)
{
    if (!_enabled) return;
    // the built-in demo's vehicles going away when it ends are not a link loss
    if ((key.startsWith(QLatin1String("link")) || key.startsWith(QLatin1String("glost"))) && _demoEnded.isValid() && _demoEnded.elapsed() < 8000) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE skip" << key << "(demo ended)";
        return;
    }
    const QString id = phraseForAlert(key, level);
    if (!id.isEmpty() && _phrases.value(id).group == QLatin1String("acact") && !_acact) return;
    // system voice: the alert's own words, as before; pack: the matching recorded phrase if there is one
    _enqueue(id.isEmpty() ? QStringLiteral("alert:") + key : id, sysid, level, text, false);
}

void MLVoice::preview(const QString &id, int sysid)
{
    _enqueue(id, sysid, 1, QString(), true);
}

void MLVoice::_enqueue(const QString &id, int sysid, int level, const QString &fallbackText, bool force)
{
    // hold-off: the same announcement for the same vehicle is not repeated within a while
    const QString key = id + QLatin1Char('@') + QString::number(sysid);
    const qint64 now = _clock.elapsed();
    const qint64 hold = level >= 4 ? 15000 : (level >= 2 ? 20000 : (id == QLatin1String("wp_reached") ? 3000 : 8000));
    if (!force && _lastSaid.contains(key) && now - _lastSaid.value(key) < hold) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE hold" << key;
        return;
    }
    _lastSaid.insert(key, now);

    const bool vehicleOrAlert = sysid > 0 || level >= 2;
    const bool demoPrefix = _demo && vehicleOrAlert && !id.startsWith(QLatin1String("demo_"));
    const Phrase p = _phrases.value(id);
    // system voice in an English UI: the English text (an OS without a Korean voice could not read Korean)
    const bool english = QSettings().value(QStringLiteral("MobilityLab/uiLanguage")).toString() == QLatin1String("en");
    QString text = !fallbackText.isEmpty() ? fallbackText : (english && !p.en.isEmpty() ? p.en : p.text);

    Item it;
    it.id = key;
    it.level = level;
    if (!_packPath.isEmpty()) {
        const QString clip = id.startsWith(QLatin1String("alert:")) ? QString() : _clip(id, sysid);
        if (!clip.isEmpty()) {
            if (demoPrefix && !_packFiles.value(QStringLiteral("pre_demo")).isEmpty()) it.files << _packFiles.value(QStringLiteral("pre_demo"));
            // a vehicle event without its numbered clip: the generic clip (the number is lost, not invented)
            it.files << clip;
        }
    }
    if (it.files.isEmpty()) {
        if (text.isEmpty()) return;
        // the generic phrase for a vehicle event names the vehicle in front when spoken by the system voice
        if (fallbackText.isEmpty() && sysid > 0) {
            const Phrase p1 = _phrases.value(id + QStringLiteral("@1"));
            QString t1 = english ? p1.en : p1.text;
            if (!t1.isEmpty()) text = english ? t1.replace(QStringLiteral("Vehicle 1"), QStringLiteral("Vehicle ") + QString::number(sysid))
                                              : t1.replace(QStringLiteral("1번"), QString::number(sysid) + QStringLiteral("번"));
        }
        it.text = (demoPrefix ? (english ? QStringLiteral("Demo. ") : QStringLiteral("데모. ")) : QString()) + text;
    }

    qCWarning(MLVoiceLog).noquote() << "MLVOICE queue" << key << "level" << level << (it.files.isEmpty() ? QStringLiteral("tts") : QStringLiteral("wav ") + QString::number(it.files.size()))
                                    << "demo" << demoPrefix;

    // emergency first: stop a lower announcement that is playing and drop the lower ones waiting
    if (level >= 4 && !_speakingId.isEmpty() && _cur.level < 4) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE interrupt" << _speakingId << "for" << key;
        for (int i = _queue.size() - 1; i >= 0; i--) {
            if (_queue[i].level < 4) _queue.removeAt(i);
        }
        if (_fx) _fx->stop();
        _guard.stop();
        _speakingId.clear();
        _fileIdx = -1;
    }
    int pos = 0;
    while (pos < _queue.size() && _queue[pos].level >= level) pos++;
    _queue.insert(pos, it);
    while (_queue.size() > kQueueMax) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE drop" << _queue.last().id;
        _queue.removeLast();
    }
    if (_speakingId.isEmpty()) {
        _next();
    }
}

void MLVoice::_next()
{
    if (_queue.isEmpty()) {
        _speakingId.clear();
        emit speakingChanged();
        return;
    }
    _cur = _queue.takeFirst();
    _speakingId = _cur.id;
    emit speakingChanged();
    if (_cur.files.isEmpty()) {
        // system voice (QGC text-to-speech; it queues and plays by itself)
        qCWarning(MLVoiceLog).noquote() << "MLVOICE say" << _cur.id << _cur.text;
        AudioOutput::instance()->say(_cur.text);
        QTimer::singleShot(0, this, &MLVoice::_finishItem);
        return;
    }
    if (!_fx) {
        _fx = new QSoundEffect(this);
        connect(_fx, &QSoundEffect::statusChanged, this, [this]() {
            if (_fileIdx < 0) return;
            if (_fx->status() == QSoundEffect::Ready && !_fx->isPlaying()) {
                _fx->play();
            } else if (_fx->status() == QSoundEffect::Error) {
                qCWarning(MLVoiceLog).noquote() << "MLVOICE error" << _fx->source().toLocalFile();
                _playFile();
            }
        });
        connect(_fx, &QSoundEffect::playingChanged, this, [this]() {
            if (_fileIdx >= 0 && !_fx->isPlaying() && _fx->status() == QSoundEffect::Ready) {
                _playFile();
            }
        });
    }
    _fx->setVolume(static_cast<float>(_volume));
    _fileIdx = -1;
    qCWarning(MLVoiceLog).noquote() << "MLVOICE play" << _cur.id << QFileInfo(_cur.files.last()).fileName();
    _playFile();
}

void MLVoice::_playFile()
{
    _guard.stop();
    _fileIdx++;
    if (_fileIdx >= _cur.files.size()) {
        _finishItem();
        return;
    }
    const QUrl u = QUrl::fromLocalFile(_cur.files[_fileIdx]);
    _guard.start(12000);
    if (_fx->source() == u && _fx->status() == QSoundEffect::Ready) {
        _fx->play();
    } else {
        _fx->setSource(u);
    }
}

void MLVoice::_finishItem()
{
    _guard.stop();
    _fileIdx = -1;
    qCWarning(MLVoiceLog).noquote() << "MLVOICE done" << _cur.id;
    _speakingId.clear();
    _next();
}

void MLVoice::stop()
{
    _queue.clear();
    _guard.stop();
    _fileIdx = -1;
    if (_fx) _fx->stop();
    _speakingId.clear();
    emit speakingChanged();
}

QString MLVoice::registerPack(const QString &folder)
{
    QString src = folder;
    if (src.startsWith(QLatin1String("file:"))) src = QUrl(src).toLocalFile();
    QFile f(QDir(src).filePath(QStringLiteral("voicepack.json")));
    if (!f.open(QIODevice::ReadOnly)) return tr("voicepack.json 이 없는 폴더입니다");
    const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
    if (o.value(QStringLiteral("format")).toString() != QLatin1String("mobilitylab-voicepack")) return tr("MobilityLab 음성팩 형식이 아닙니다");
    QString id = o.value(QStringLiteral("id")).toString();
    id.remove(QRegularExpression(QStringLiteral("[^A-Za-z0-9_.-]")));
    if (id.isEmpty()) return tr("음성팩 id 가 없습니다");
    const QJsonArray a = o.value(QStringLiteral("phrases")).toArray();
    int ok = 0;
    for (const QJsonValue &v : a) {
        if (QFileInfo::exists(QDir(src).filePath(v.toObject().value(QStringLiteral("file")).toString()))) ok++;
    }
    if (ok == 0) return tr("WAV 파일이 없습니다");
    const QString dst = QDir(packDir()).filePath(id);
    if (QDir(dst).exists() && QFileInfo(dst).canonicalFilePath() != QFileInfo(src).canonicalFilePath()) {
        QDir(dst).removeRecursively();            // replacing an older copy of the same pack
    }
    QDir().mkpath(dst);
    QDirIterator it(src, QDir::Files, QDirIterator::NoIteratorFlags);
    while (it.hasNext()) {
        const QString file = it.next();
        const QString name = QFileInfo(file).fileName();
        if (name.endsWith(QLatin1String(".wav"), Qt::CaseInsensitive) || name == QLatin1String("voicepack.json")
            || name.endsWith(QLatin1String(".txt"), Qt::CaseInsensitive)) {
            QFile::copy(file, QDir(dst).filePath(name));
        }
    }
    qCWarning(MLVoiceLog).noquote() << "MLVOICE registered" << id << ok << "clips →" << dst;
    rescan();
    setPack(id);
    return QString();
}
