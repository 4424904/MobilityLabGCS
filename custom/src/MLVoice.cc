#include "MLVoice.h"
#include "MLConnInfo.h"

#include "AppSettings.h"
#include "AudioOutput.h"
#include "ParameterManager.h"
#include "SettingsManager.h"
#include "FactGroup.h"
#include "MissionItem.h"
#include "MissionManager.h"
#include "MultiVehicleManager.h"
#include "QmlObjectListModel.h"
#include "Vehicle.h"
#include "VehicleLinkManager.h"

#include <QtCore/QCoreApplication>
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
#include <QtCore/QBuffer>
#include <QtTextToSpeech/QTextToSpeech>
#include <QtCore/QtEndian>
#include <QtMultimedia/QAudioDevice>
#include <QtMultimedia/QAudioFormat>
#include <QtMultimedia/QAudioSink>
#include <QtMultimedia/QMediaDevices>

Q_LOGGING_CATEGORY(MLVoiceLog, "MobilityLab.Voice")

namespace {
const char *kGroup = "MLVoice";
constexpr int kQueueMax = 6;

// alert-centre key prefix → phrase (level decides between the two battery phrases / pair phrases)
QString phraseForAlert(const QString &key, int level)
{
    // "glost" (ACACT not receiving a vehicle's position) is not a link loss of the vehicle itself: no clip
    // v1.3.11: RC receiver signal (rcok = restored; checked first, it also starts with "rc")
    if (key.startsWith(QLatin1String("rcok"))) return QStringLiteral("rc_back");
    if (key.startsWith(QLatin1String("rcnr"))) return QStringLiteral("rc_noreport");      // v1.3.25 (was taken for rc_lost)
    if (key.startsWith(QLatin1String("glost"))) return QStringLiteral("acact_glost");     // v1.3.25
    if (key == QLatin1String("xtalk")) return QStringLiteral("modem_xtalk");               // v1.3.25
    if (key == QLatin1String("opmode")) return QStringLiteral("opmode_check");             // v1.3.25
    if (key.startsWith(QLatin1String("rc"))) return QStringLiteral("rc_lost");
    if (key.startsWith(QLatin1String("link"))) return QStringLiteral("link_lost");
    if (key.startsWith(QLatin1String("hdop"))) return QStringLiteral("gps_degraded");
    if (key == QLatin1String("guardoff")) return QStringLiteral("acact_off_flying");
    if (key.startsWith(QLatin1String("bat"))) return level >= 3 ? QStringLiteral("batt_crit") : QStringLiteral("batt_low");
    if (key.startsWith(QLatin1String("gps"))) return QStringLiteral("gps_bad");
    if (key.startsWith(QLatin1String("sens"))) return QStringLiteral("check_vehicle");
    if (key.startsWith(QLatin1String("dup"))) return QStringLiteral("dup_id");          // v1.3.16 (v1.3.15: check_vehicle)
    if (key.startsWith(QLatin1String("tgt"))) return QStringLiteral("target_changed");  // v1.3.16 command target moved
    if (key.startsWith(QLatin1String("unst"))) return QStringLiteral("conn_unstable");  // v1.3.17 telemetry dropping again and again
    if (key == QLatin1String("ogcs")) return QStringLiteral("other_gcs");               // v1.3.17 another ground-control program
    if (key.startsWith(QLatin1String("avoid"))) return QStringLiteral("acact_avoid");
    if (key.startsWith(QLatin1String("lock"))) return QStringLiteral("operator_ctrl");
    if (key.startsWith(QLatin1String("pair"))) return level >= 4 ? QStringLiteral("collision_emerg") : QStringLiteral("acact_risk");
    return QString();
}

// flight mode name as the firmware plugin reports it (English, or translated with the UI) → phrase id
QString phraseForMode(const QString &mode)
{
    static const QList<QPair<const char *, const char *>> table = {
        {"Manual", "mode_manual"}, {"Stabilized", "mode_stab"}, {"Stabilize", "mode_stab"}, {"Acro", "mode_acro"},
        {"Altitude", "mode_althold"}, {"Altitude Hold", "mode_althold"}, {"Position", "mode_position"},
        {"Position Hold", "mode_poshold"}, {"Loiter", "mode_loiter"}, {"Hold", "mode_hold"}, {"Mission", "mode_mission"},
        {"Auto", "mode_auto"}, {"Return", "mode_return"}, {"RTL", "mode_return"}, {"AutoRTL", "mode_return"},
        {"Safe Recovery", "mode_return"}, {"Smart RTL", "mode_smartrtl"}, {"Land", "mode_land"}, {"Precision Land", "mode_precland"},
        {"Offboard", "mode_offboard"}, {"Guided", "mode_guided"}, {"Brake", "mode_brake"}, {"Takeoff", "mode_takeoff"},
        {"VTOL Takeoff", "mode_takeoff"}, {"Follow Me", "mode_follow"}, {"Follow", "mode_follow"}, {"Orbit", "mode_orbit"},
        {"Circle", "mode_orbit"}, {"Sport", "mode_sport"}, {"Drift", "mode_drift"}, {"Autotune", "mode_autotune"},
        {"Termination", "mode_termination"},
    };
    static const char *contexts[] = {"PX4FirmwarePlugin", "ArduCopterFirmwarePlugin", "ArduPlaneFirmwarePlugin", "ArduRoverFirmwarePlugin", "APMFirmwarePlugin"};
    if (mode.isEmpty() || mode.startsWith(QLatin1String("Unknown")) || mode.compare(QLatin1String("Ready"), Qt::CaseInsensitive) == 0) {
        return QString();
    }
    for (const auto &e : table) {
        if (mode.compare(QLatin1String(e.first), Qt::CaseInsensitive) == 0) return QString::fromLatin1(e.second);
    }
    for (const auto &e : table) {
        for (const char *c : contexts) {
            if (mode == QCoreApplication::translate(c, e.first)) return QString::fromLatin1(e.second);
        }
    }
    return QStringLiteral("mode_other");
}

// 16-bit PCM WAV (as build_pack.py writes; also 8/24/32-bit int and 32-bit float) → samples (−1..1), channels, rate
bool decodeWav(const QByteArray &b, QVector<float> &out, int &channels, int &rate)
{
    if (b.size() < 44 || !b.startsWith("RIFF") || b.mid(8, 4) != "WAVE") return false;
    int pos = 12, fmtTag = 0, bits = 0;
    channels = 0;
    rate = 0;
    const char *d = b.constData();
    while (pos + 8 <= b.size()) {
        const QByteArray id = b.mid(pos, 4);
        const quint32 len = qFromLittleEndian<quint32>(d + pos + 4);
        const int body = pos + 8;
        if (len > static_cast<quint32>(b.size() - body)) {
            if (id != "data") return false;
        }
        if (id == "fmt " && len >= 16) {
            fmtTag = qFromLittleEndian<quint16>(d + body);
            channels = qFromLittleEndian<quint16>(d + body + 2);
            rate = static_cast<int>(qFromLittleEndian<quint32>(d + body + 4));
            bits = qFromLittleEndian<quint16>(d + body + 14);
            if (fmtTag == 0xFFFE && len >= 26) fmtTag = qFromLittleEndian<quint16>(d + body + 24);   // WAVE_FORMAT_EXTENSIBLE
        } else if (id == "data") {
            if (channels < 1 || channels > 8 || rate < 4000 || rate > 192000 || bits == 0) return false;
            const int n = static_cast<int>(qMin<qint64>(len, b.size() - body)) / (bits / 8);
            out.resize(n);
            const char *p = d + body;
            for (int i = 0; i < n; i++) {
                if (fmtTag == 3 && bits == 32) out[i] = qFromLittleEndian<float>(p + 4 * i);
                else if (bits == 16) out[i] = qFromLittleEndian<qint16>(p + 2 * i) / 32768.0f;
                else if (bits == 8) out[i] = (static_cast<quint8>(p[i]) - 128) / 128.0f;
                else if (bits == 24) { const quint8 *q = reinterpret_cast<const quint8 *>(p + 3 * i); out[i] = static_cast<qint32>((q[2] << 24) | (q[1] << 16) | (q[0] << 8)) / 2147483648.0f; }
                else if (bits == 32) out[i] = qFromLittleEndian<qint32>(p + 4 * i) / 2147483648.0f;
                else return false;
            }
            return fmtTag == 1 || fmtTag == 3;
        }
        pos = body + static_cast<int>(len) + (len & 1);
    }
    return false;
}

// samples → the device format (linear resampling, channel up/down mix)
QByteArray convertPcm(const QVector<float> &in, int inCh, int inRate, const QAudioFormat &f)
{
    const int outCh = qMax(1, f.channelCount());
    const int outRate = f.sampleRate() > 0 ? f.sampleRate() : inRate;
    const int inFrames = in.size() / inCh;
    const qint64 outFrames = inFrames > 0 ? static_cast<qint64>(inFrames) * outRate / inRate : 0;
    const int bps = f.bytesPerSample();
    QByteArray out;
    out.resize(static_cast<qsizetype>(outFrames * outCh * bps));
    char *o = out.data();
    for (qint64 k = 0; k < outFrames; k++) {
        const double t = static_cast<double>(k) * inRate / outRate;
        const int i0 = qMin(static_cast<int>(t), inFrames - 1);
        const int i1 = qMin(i0 + 1, inFrames - 1);
        const float w = static_cast<float>(t - i0);
        for (int c = 0; c < outCh; c++) {
            const int ic = qMin(c, inCh - 1);
            float v = in[i0 * inCh + ic] * (1.0f - w) + in[i1 * inCh + ic] * w;
            v = qBound(-1.0f, v, 1.0f);
            char *dst = o + (k * outCh + c) * bps;
            switch (f.sampleFormat()) {
            case QAudioFormat::Float: qToLittleEndian<float>(v, dst); break;
            case QAudioFormat::Int32: qToLittleEndian<qint32>(static_cast<qint32>(v * 2147483647.0f), dst); break;
            case QAudioFormat::UInt8: *reinterpret_cast<quint8 *>(dst) = static_cast<quint8>(qBound(0, static_cast<int>(v * 127.0f + 128.0f), 255)); break;
            default: qToLittleEndian<qint16>(static_cast<qint16>(v * 32767.0f), dst); break;
            }
        }
    }
    return out;
}
}

MLVoice::MLVoice(QObject *parent)
    : QObject(parent)
{
    _clock.start();
    // v1.3.16: check the PC's speech engine once at start-up (status shown in the alert center)
    QTimer::singleShot(4000, this, [this]() { _ttsEngine(); });
    QSettings s;
    s.beginGroup(QLatin1String(kGroup));
    _enabled = s.value(QStringLiteral("enabled"), true).toBool();
    if (s.contains(QStringLiteral("muted"))) {
        _muted = s.value(QStringLiteral("muted")).toStringList();
    } else {
        // settings from v1.3.3 and earlier: "general" switched off every ordinary announcement
        if (!s.value(QStringLiteral("general"), true).toBool()) {
            _muted << QStringLiteral("conn") << QStringLiteral("arm") << QStringLiteral("flight") << QStringLiteral("mission")
                   << QStringLiteral("mode") << QStringLiteral("plan") << QStringLiteral("demo");
        }
        if (!s.value(QStringLiteral("acact"), true).toBool()) {
            _muted << QStringLiteral("acact");
        }
    }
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
        // v1.3.17: say how it connected (Wi-Fi / USB / radio / network) when that is known for certain
        QTimer::singleShot(1500, this, [this, id]() {
            QString pid = QStringLiteral("connected");
            if (MLConnInfo *ci = MLConnInfo::instance()) {
                ci->refresh();
                static const QHash<QString, QString> byKind = {
                    {QStringLiteral("wifi"), QStringLiteral("conn_wifi")}, {QStringLiteral("usb"), QStringLiteral("conn_usb")},
                    {QStringLiteral("radio"), QStringLiteral("conn_radio")}, {QStringLiteral("ethernet"), QStringLiteral("conn_net")},
                    {QStringLiteral("network"), QStringLiteral("conn_net")}, {QStringLiteral("tcp"), QStringLiteral("conn_net")},
                };
                const QString k = byKind.value(ci->routeKind(id));
                // a pack made before v4.4 has no such clip: its own "연결 완료" rather than the system voice
                if (!k.isEmpty() && (_packPath.isEmpty() || !_clip(k, id).isEmpty())) {
                    pid = k;
                }
            }
            event(pid, id);
        });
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
    _poll.setInterval(500);     // v1.3.44: altitude callouts while descending
    connect(&_poll, &QTimer::timeout, this, &MLVoice::_pollVehicles);
    _poll.start();
    _devices = new QMediaDevices(this);
    connect(_devices, &QMediaDevices::audioOutputsChanged, this, [this]() {
        // a headset / speaker was plugged or unplugged: the clip being played is dropped, the next one
        // opens the new default output
        if (_sink) {
            // v1.3.18: only when the default output really is another device (Windows also signals this when a
            // device property changes or another program opens an output — every clip was cut short)
            const QByteArray now = QMediaDevices::defaultAudioOutput().id();
            if (now == _sinkDevId) {
                qCWarning(MLVoiceLog).noquote() << "MLVOICE audio outputs changed — same default output, clip continues";
                return;
            }
            qCWarning(MLVoiceLog).noquote() << "MLVOICE audio outputs changed — current clip stopped";
            _stopSink();
            const int gen = _clipGen;
            QTimer::singleShot(0, this, [this, gen]() { if (gen == _clipGen) _playFile(); });
        }
    });
    _guard.setSingleShot(true);
    connect(&_guard, &QTimer::timeout, this, [this]() {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE timeout" << _speakingId;
        if (_fileIdx == 0x7fff) {           // speech item: the engine never reported the end
            if (_tts && _ttsBusy) { _ttsBusy = false; _tts->stop(QTextToSpeech::BoundaryHint::Immediate); }
            _finishItem();
            return;
        }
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
    s.setValue(QStringLiteral("muted"), _muted);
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
        _modeChanged(v, prev, mode);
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
    // v1.3.44 the vehicle confirmed (or refused) a parameter write from this GCS
    if (ParameterManager *pm = v->parameterManager()) {
        connect(pm, &ParameterManager::_paramSetSuccess, this, [this, v](int, const QString &n) { _paramWritten(v, n, true); });
        connect(pm, &ParameterManager::_paramSetFailure, this, [this, v](int, const QString &n) { _paramWritten(v, n, false); });
    }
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

// v1.3.1: the flight mode the flight controller reports (heartbeat), whoever changed it — RC switch, GCS or
// the FC itself. The first report after connecting is not a change; the same mode is not announced twice.
void MLVoice::_modeChanged(Vehicle *v, const QString &prev, const QString &mode)
{
    VState &st = _vs[v];
    const int id = v->id();
    const bool takeoffPrev = prev.compare(QStringLiteral("takeoff"), Qt::CaseInsensitive) == 0;
    if (takeoffPrev && v->flying()) event(QStringLiteral("takeoff_done"), id);
    if (prev == v->missionFlightMode() && mode != prev && st.reachedLast) {
        event(QStringLiteral("mission_done"), id);
        st.reachedLast = false;
    }
    const QString pid = phraseForMode(mode);
    if (pid.isEmpty()) return;
    const QString said = pid == QLatin1String("mode_other") ? QStringLiteral("other:") + mode : pid;
    if (prev.isEmpty() || prev.startsWith(QLatin1String("Unknown"))) {
        st.modeSaid = said;            // first report after connecting: the current mode, not a change
        return;
    }
    if (said == st.modeSaid) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE mode same" << mode << "@" << id;
        return;
    }
    st.modeSaid = said;
    qCWarning(MLVoiceLog).noquote() << "MLVOICE mode" << prev << "->" << mode << "@" << id << pid;
    event(pid, id);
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
        _callouts(v);
        VState &st = _vs[v];
        // v1.3.46 "N번 기체, 설정을 받는 중입니다" only when loading takes a while (4 s); then "설정 받기 완료"
        if (st.seenAt < 0) st.seenAt = _clock.elapsed();
        if (!st.paramReady) {
            ParameterManager *pm = v->parameterManager();
            if (pm && pm->parametersReady()) {
                st.paramReady = true;
                if (st.paramLoadingSaid) event(QStringLiteral("param_ready"), v->id());
            } else if (pm && !st.paramLoadingSaid && _clock.elapsed() - st.seenAt > 4000) {
                st.paramLoadingSaid = true;
                event(QStringLiteral("param_loading"), v->id());
            }
        }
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
bool MLVoice::general() const
{
    for (const char *k : {"conn", "arm", "flight", "mission", "mode", "plan", "demo", "cal", "setup"}) {
        if (_muted.contains(QLatin1String(k))) return false;
    }
    return true;
}
void MLVoice::setGeneral(bool v)
{
    for (const char *k : {"conn", "arm", "flight", "mission", "mode", "plan", "demo"}) {
        setTopic(QLatin1String(k), v);
    }
}
void MLVoice::setAcact(bool v) { setTopic(QStringLiteral("acact"), v); }

QVariantList MLVoice::topics() const
{
    struct T { const char *key, *ko, *en; bool safety; };
    static const T t[] = {
        {"conn", QT_TR_NOOP("기체 연결"), "Connection", false},
        {"arm", QT_TR_NOOP("점검·시동"), "Checks and arming", false},
        {"flight", QT_TR_NOOP("이륙·착륙"), "Takeoff and landing", false},
        {"mission", QT_TR_NOOP("임무 진행"), "Mission progress", false},
        {"mode", QT_TR_NOOP("비행 모드"), "Flight modes", false},
        {"plan", QT_TR_NOOP("미션 저장·전송"), "Mission files and upload", false},
        {"cal", QT_TR_NOOP("센서 보정 안내"), "Sensor calibration", false},
        {"setup", QT_TR_NOOP("기체 설정 안내"), "Vehicle setup", false},
        {"acact", QT_TR_NOOP("ACACT 안내"), "ACACT", false},
        {"demo", QT_TR_NOOP("데모·기록"), "Demo and records", false},
        {"battery", QT_TR_NOOP("배터리 경고"), "Battery warnings", true},
        {"link", QT_TR_NOOP("통신 경고"), "Link warnings", true},
        {"gps", QT_TR_NOOP("GPS 경고"), "GPS warnings", true},
        {"danger", QT_TR_NOOP("충돌·이상 경고"), "Collision and fault warnings", true},
    };
    QVariantList out;
    for (const T &x : t) {
        out << QVariantMap{{QStringLiteral("key"), QString::fromLatin1(x.key)}, {QStringLiteral("title"), tr(x.ko)},
                           {QStringLiteral("en"), QString::fromLatin1(x.en)}, {QStringLiteral("safety"), x.safety}};
    }
    return out;
}

QString MLVoice::topicOf(const QString &id)
{
    static const QHash<QString, QString> m = {
        {QStringLiteral("sys_start"), QStringLiteral("conn")}, {QStringLiteral("connected"), QStringLiteral("conn")},
        {QStringLiteral("conn_wifi"), QStringLiteral("conn")}, {QStringLiteral("conn_usb"), QStringLiteral("conn")},
        {QStringLiteral("conn_radio"), QStringLiteral("conn")}, {QStringLiteral("conn_net"), QStringLiteral("conn")},
        {QStringLiteral("disconnected"), QStringLiteral("conn")},
        {QStringLiteral("gps_ok"), QStringLiteral("arm")}, {QStringLiteral("preflight_ok"), QStringLiteral("arm")},
        {QStringLiteral("ready"), QStringLiteral("arm")}, {QStringLiteral("armed"), QStringLiteral("arm")},
        {QStringLiteral("disarmed"), QStringLiteral("arm")},
        {QStringLiteral("takeoff"), QStringLiteral("flight")}, {QStringLiteral("takeoff_done"), QStringLiteral("flight")},
        {QStringLiteral("landed"), QStringLiteral("flight")},
        {QStringLiteral("wp_reached"), QStringLiteral("mission")}, {QStringLiteral("mission_done"), QStringLiteral("mission")},
        {QStringLiteral("mission_saved"), QStringLiteral("plan")}, {QStringLiteral("mission_loaded"), QStringLiteral("plan")},
        {QStringLiteral("mission_restored"), QStringLiteral("plan")}, {QStringLiteral("upload_ok"), QStringLiteral("plan")},
        {QStringLiteral("upload_fail"), QStringLiteral("plan")}, {QStringLiteral("mission_checked"), QStringLiteral("plan")},
        {QStringLiteral("demo_start"), QStringLiteral("demo")}, {QStringLiteral("demo_end"), QStringLiteral("demo")},
        {QStringLiteral("record_saved"), QStringLiteral("demo")}, {QStringLiteral("report_created"), QStringLiteral("demo")},
        {QStringLiteral("test"), QStringLiteral("demo")},
        {QStringLiteral("batt_low"), QStringLiteral("battery")}, {QStringLiteral("batt_crit"), QStringLiteral("battery")},
        {QStringLiteral("link_lost"), QStringLiteral("link")}, {QStringLiteral("link_back"), QStringLiteral("link")},
        {QStringLiteral("rc_lost"), QStringLiteral("link")}, {QStringLiteral("rc_back"), QStringLiteral("link")},
        {QStringLiteral("gps_bad"), QStringLiteral("gps")}, {QStringLiteral("gps_degraded"), QStringLiteral("gps")},
        {QStringLiteral("acact_off_flying"), QStringLiteral("acact")},
    };
    const QString base = id.section(QLatin1Char('@'), 0, 0);
    if (base.startsWith(QLatin1String("mode_"))) return QStringLiteral("mode");
    if (base.startsWith(QLatin1String("cal_"))) return QStringLiteral("cal");
    if (base.startsWith(QLatin1String("alt_"))) return QStringLiteral("flight");
    if (base == QLatin1String("batt_50") || base == QLatin1String("batt_30")) return QStringLiteral("battery");
    if (base.startsWith(QLatin1String("param_")) || base == QLatin1String("orient_saved") || base.startsWith(QLatin1String("frame_"))
        || base.startsWith(QLatin1String("esc_"))) return QStringLiteral("setup");
    if (base.startsWith(QLatin1String("pf_"))) return QStringLiteral("flight");
    if (base.startsWith(QLatin1String("log_"))) return QStringLiteral("demo");
    if (base.startsWith(QLatin1String("rc_cal")) || base.startsWith(QLatin1String("sw_")) || base.startsWith(QLatin1String("motor_"))
        || base.startsWith(QLatin1String("fw_"))) return QStringLiteral("setup");
    if (base.startsWith(QLatin1String("acact_")) || base == QLatin1String("operator_ctrl")) return QStringLiteral("acact");
    return m.value(base, QStringLiteral("danger"));
}

void MLVoice::setTopic(const QString &key, bool on)
{
    if (on == !_muted.contains(key)) return;
    if (on) _muted.removeAll(key); else _muted.append(key);
    _save();
    emit settingsChanged();
}

void MLVoice::setAllTopics(bool on)
{
    if (on == _muted.isEmpty()) return;
    _muted.clear();
    if (!on) {
        for (const QVariant &t : topics()) _muted << t.toMap().value(QStringLiteral("key")).toString();
    }
    _save();
    emit settingsChanged();
}
void MLVoice::setVolume(double v)
{
    v = std::clamp(v, 0.0, 1.0);
    if (!qFuzzyCompare(v + 1.0, _volume + 1.0)) {
        _volume = v;
        if (_sink) _sink->setVolume(_volume);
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
    if (_muted.contains(topicOf(id))) return;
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
    QString id = phraseForAlert(key, level);
    // a pack made before a phrase existed (e.g. winter-test v4.1 has no rc_lost): a close recorded phrase in the
    // pack's own voice instead of switching to the system voice mid-session; the banner carries the detail
    if (!_packPath.isEmpty() && !id.isEmpty() && _clip(id, sysid).isEmpty()) {
        static const QHash<QString, QString> fallback = {
            {QStringLiteral("rc_lost"), QStringLiteral("check_vehicle")},
            {QStringLiteral("dup_id"), QStringLiteral("check_vehicle")},      // packs before v4.3
            {QStringLiteral("conn_unstable"), QStringLiteral("check_vehicle")},   // packs before v4.4
        };
        const QString alt = fallback.value(id);
        if (!alt.isEmpty() && !_clip(alt, sysid).isEmpty()) {
            qCWarning(MLVoiceLog).noquote() << "MLVOICE pack has no" << id << "- using" << alt;
            id = alt;
        }
    }
    if (_muted.contains(topicOf(id.isEmpty() ? key : id))) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE muted topic" << key;
        return;
    }
    // system voice: the alert's own words, as before; pack: the matching recorded phrase if there is one
    // v1.3.25: with a pack, an alert without its own recorded phrase is not read by the system voice in the
    // middle of the pack's voice: "알림을 확인하세요." in the pack's voice, the banner carries the words
    if (!_packPath.isEmpty() && (id.isEmpty() || _clip(id, sysid).isEmpty()) && !_clip(QStringLiteral("alert_generic"), 0).isEmpty()) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE pack has no phrase for" << key << "- alert_generic";
        id = QStringLiteral("alert_generic");
        sysid = 0;
    }
    _eventAlert = (key.startsWith(QLatin1String("rc")) && !key.startsWith(QLatin1String("rcnr"))) || key.startsWith(QLatin1String("link"));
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
    // v1.3.15: RC / link lost and restored are events, not lasting conditions: each new occurrence is spoken
    // (the alert center already raises them once per occurrence); a 3 s guard only against bit flicker
    const bool event = _eventAlert || id == QLatin1String("rc_lost") || id == QLatin1String("rc_back") || id == QLatin1String("link_lost");
    _eventAlert = false;
    const qint64 hold = event ? 3000 : (level >= 4 ? 15000 : (level >= 2 ? 20000 : (id == QLatin1String("wp_reached") ? 3000 : 8000)));
    const bool modeItem = id.startsWith(QLatin1String("mode_"));
    if (!force && !modeItem && _lastSaid.contains(key) && now - _lastSaid.value(key) < hold) {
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
    it.queuedAt = now;
    if (modeItem && sysid > 0) it.slot = QStringLiteral("mode@") + QString::number(sysid);
    if (!_packPath.isEmpty()) {
        QString clip = id.startsWith(QLatin1String("alert:")) ? QString() : _clip(id, sysid);
        // v1.3.15: a warning about one vehicle must say which one. Without that vehicle's numbered clip (packs
        // have 1-4) the system voice reads the numbered text instead of the generic clip.
        const bool numbered = sysid > 0 && _packFiles.contains(id + QLatin1Char('@') + QString::number(sysid));
        QString numPre;
        if (!clip.isEmpty() && sysid > 0 && level >= 2 && !numbered && _phrases.contains(id + QStringLiteral("@1"))) {
            // v1.3.25: vehicle numbers beyond the recorded 1-4: the number and "기체." in the pack's voice before
            // the generic clip ("오. 기체. 위험. 조종기 신호 끊김.") instead of switching to the system voice
            const QString n = _packFiles.value(QStringLiteral("num_") + QString::number(sysid));
            const QString g = _packFiles.value(QStringLiteral("uav_n"));
            if (!n.isEmpty() && !g.isEmpty()) {
                qCWarning(MLVoiceLog).noquote() << "MLVOICE no numbered clip" << id << sysid << "- number + generic in the pack voice";
                numPre = n + QLatin1Char('\n') + g;
            } else {
                qCWarning(MLVoiceLog).noquote() << "MLVOICE no numbered clip" << id << sysid << "- system voice with the number";
                clip.clear();
            }
        }
        if (!clip.isEmpty()) {
            if (demoPrefix && !_packFiles.value(QStringLiteral("pre_demo")).isEmpty()) it.files << _packFiles.value(QStringLiteral("pre_demo"));
            if (!numPre.isEmpty()) it.files << numPre.split(QLatin1Char('\n'));
            // a vehicle event without its numbered clip: the generic clip (the number is lost, not invented)
            it.files << clip;
        }
    }
    // v1.3.43 one voice: with a voice pack, an information announcement that the pack has no clip for (a pack made
    // before the phrase existed) is not read by the system voice in the middle of the pack's voice; it is skipped and
    // the screen still shows it. Warnings (level 2+) already fall back to the pack's "알림을 확인하세요." (alert()).
    if (it.files.isEmpty() && !_packPath.isEmpty() && level < 2 && !force) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE pack has no" << id << "- skipped (one voice)";
        return;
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

    if (level >= 2) {
        _lastAlert = it;            // v1.3.19: "다시 듣기"
        emit lastAlertChanged();
    }
    _insert(it);
}

void MLVoice::_insert(Item it)
{
    const QString key = it.id;
    const int level = it.level;
    // emergency first: stop a lower announcement that is playing and drop the lower ones waiting
    if (level >= 4 && !_speakingId.isEmpty() && _cur.level < 4) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE interrupt" << _speakingId << "for" << key;
        for (int i = _queue.size() - 1; i >= 0; i--) {
            if (_queue[i].level < 4) _queue.removeAt(i);
        }
        _stopSink();
        _guard.stop();
        _speakingId.clear();
        _fileIdx = -1;
    }
    // a newer flight mode of the same vehicle replaces the one still waiting (only the latest is useful)
    if (!it.slot.isEmpty()) {
        for (int i = _queue.size() - 1; i >= 0; i--) {
            if (_queue[i].slot == it.slot) {
                qCWarning(MLVoiceLog).noquote() << "MLVOICE replace" << _queue[i].id << "by" << key;
                _queue.removeAt(i);
            }
        }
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

// v1.3.19: an announcement made of several recorded parts ("1번 기체 상태." "배터리" "칠십육" "퍼센트" …).
// The pack's clips when every part is recorded, otherwise the system voice reads text. force: no hold-off
// (asked for by the operator).
void MLVoice::sayParts(const QString &key, const QStringList &parts, int level, const QString &text, int sysid, bool force)
{
    if (!_enabled) return;
    const QString k = key + QLatin1Char('@') + QString::number(sysid);
    const qint64 now = _clock.elapsed();
    if (!force && _lastSaid.contains(k) && now - _lastSaid.value(k) < (level >= 3 ? 15000 : 30000)) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE hold" << k;
        return;
    }
    _lastSaid.insert(k, now);
    Item it;
    it.id = k;
    it.level = level;
    it.queuedAt = now;
    if (!_packPath.isEmpty()) {
        for (const QString &part : parts) {
            const QString f = _packFiles.value(part);
            if (f.isEmpty()) {
                qCWarning(MLVoiceLog).noquote() << "MLVOICE pack has no" << part << "- system voice for" << key;
                it.files.clear();
                break;
            }
            it.files << f;
        }
    }
    if (it.files.isEmpty()) {
        if (text.isEmpty()) return;
        it.text = text;
    }
    qCWarning(MLVoiceLog).noquote() << "MLVOICE queue" << k << "level" << level << (it.files.isEmpty() ? QStringLiteral("tts") : QStringLiteral("wav ") + QString::number(it.files.size()))
                                    << "parts" << parts.join(QLatin1Char(' '));
    if (level >= 2) {
        _lastAlert = it;
        emit lastAlertChanged();
    }
    _insert(it);
}

void MLVoice::modeSwitch(int position, const QString &modeName)
{
    if (position < 1 || position > 6) return;
    QString m = modeName.trimmed();
    QString pid = (m.isEmpty() || m.compare(QLatin1String("Unassigned"), Qt::CaseInsensitive) == 0) ? QStringLiteral("sw_unassigned") : phraseForMode(m);
    if (pid.isEmpty() || pid == QLatin1String("mode_other")) pid = QStringLiteral("sw_other");
    guide({QStringLiteral("sw_pos_%1").arg(position), pid});
}

void MLVoice::guide(const QStringList &ids, int level)
{
    if (!_enabled || ids.isEmpty()) return;
    if (_muted.contains(topicOf(ids.first()))) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE muted topic guide" << ids.join(QLatin1Char(' '));
        return;
    }
    const bool english = QSettings().value(QStringLiteral("MobilityLab/uiLanguage")).toString() == QLatin1String("en");
    Item it;
    it.id = QStringLiteral("guide:") + ids.join(QLatin1Char('+'));
    it.level = level;
    it.queuedAt = _clock.elapsed();
    it.slot = QStringLiteral("guide");
    QStringList texts;
    for (const QString &id : ids) {
        const Phrase p = _phrases.value(id);
        texts << ((english && !p.en.isEmpty()) ? p.en : p.text);
    }
    if (!_packPath.isEmpty()) {
        for (const QString &id : ids) {
            const QString f = _clip(id, 0);
            if (f.isEmpty()) {
                // v1.3.43 one voice: a pack without the phrase (made before it existed) → nothing is said for an
                // information step (the screen shows it); a warning step is read by the system voice
                qCWarning(MLVoiceLog).noquote() << "MLVOICE pack has no" << id << (level < 2 ? "- guidance skipped (one voice)" : "- system voice for the guidance");
                if (level < 2) return;
                it.files.clear();
                break;
            }
            it.files << f;
        }
    }
    if (it.files.isEmpty()) {
        it.text = texts.join(QLatin1Char(' ')).trimmed();
        if (it.text.isEmpty()) return;
        if (_demo) it.text = (english ? QStringLiteral("Demo. ") : QStringLiteral("데모. ")) + it.text;
    } else if (_demo && !_packFiles.value(QStringLiteral("pre_demo")).isEmpty()) {
        it.files.prepend(_packFiles.value(QStringLiteral("pre_demo")));   // demo vehicles: "데모." first, as other announcements
    }
    qCWarning(MLVoiceLog).noquote() << "MLVOICE queue" << it.id << "level" << level << (it.files.isEmpty() ? QStringLiteral("tts") : QStringLiteral("wav ") + QString::number(it.files.size()));
    _insert(it);
}

bool MLVoice::replayLast()
{
    if (!_enabled || (_lastAlert.files.isEmpty() && _lastAlert.text.isEmpty())) return false;
    Item it = _lastAlert;
    it.id = QStringLiteral("replay:") + _lastAlert.id;
    it.slot.clear();
    it.queuedAt = _clock.elapsed();
    qCWarning(MLVoiceLog).noquote() << "MLVOICE replay" << _lastAlert.id;
    _insert(it);
    return true;
}

void MLVoice::_next()
{
    if (_queue.isEmpty()) {
        _speakingId.clear();
        emit speakingChanged();
        return;
    }
    _cur = _queue.takeFirst();
    // an ordinary announcement that waited too long is out of date by now (warnings are always said)
    while (_cur.level <= 2 && _clock.elapsed() - _cur.queuedAt > 6000) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE stale" << _cur.id << (_clock.elapsed() - _cur.queuedAt) << "ms";
        if (_queue.isEmpty()) {
            _speakingId.clear();
            emit speakingChanged();
            return;
        }
        _cur = _queue.takeFirst();
    }
    _speakingId = _cur.id;
    emit speakingChanged();
    if (_cur.files.isEmpty()) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE say" << _cur.id << _cur.text;
        // v1.3.15: our own speech engine, one item at a time — the priority order of this queue holds, an
        // emergency can stop it, and QGC's mute (set while a voice pack is used) does not silence an alert that
        // has no recorded clip. QGC's speech only when no engine is available on this PC.
        if (QTextToSpeech *tts = _ttsEngine()) {
            _ttsBusy = true;
            tts->setVolume(std::clamp(_volume, 0.0, 1.0));
            tts->say(_cur.text);
            _fileIdx = 0x7fff;          // no clip: a guard timeout ends the item
            _guard.start(4000 + 160 * int(_cur.text.size()));
            return;
        }
        AudioOutput::instance()->say(_cur.text);
        QTimer::singleShot(0, this, &MLVoice::_finishItem);
        return;
    }
    _fileIdx = -1;
    qCWarning(MLVoiceLog).noquote() << "MLVOICE play" << _cur.id << QFileInfo(_cur.files.last()).fileName();
    _playFile();
}

QTextToSpeech *MLVoice::_ttsEngine()
{
    if (_ttsFailed) {
        return nullptr;
    }
    if (!_tts) {
        _tts = new QTextToSpeech(this);
        if (_tts->state() == QTextToSpeech::Error) {
            qCWarning(MLVoiceLog).noquote() << "MLVOICE tts engine unavailable:" << _tts->errorString() << "- QGC speech is used";
            _tts->deleteLater();
            _tts = nullptr;
            _ttsFailed = true;
            _setTtsStatus(QStringLiteral("noEngine"));
            return nullptr;
        }
        // a Korean voice for a Korean UI when the PC has one (otherwise the default voice reads what it can)
        const bool english = QSettings().value(QStringLiteral("MobilityLab/uiLanguage")).toString() == QLatin1String("en");
        const QLocale want = english ? QLocale(QLocale::English) : QLocale(QLocale::Korean);
        bool found = false;
        for (const QLocale &l : _tts->availableLocales()) {
            if (l.language() == want.language()) {
                _tts->setLocale(l);
                found = true;
                break;
            }
        }
        // v1.3.16: tell the operator when this PC cannot read Korean warnings aloud (recorded pack clips still play)
        _setTtsStatus(found ? QStringLiteral("ok") : QStringLiteral("noKorean"));
        connect(_tts, &QTextToSpeech::stateChanged, this, [this](QTextToSpeech::State st) {
            if (st == QTextToSpeech::Ready && _ttsBusy) {
                _ttsBusy = false;
                QTimer::singleShot(150, this, [this]() { if (_fileIdx == 0x7fff) _finishItem(); });
            } else if (st == QTextToSpeech::Error && _ttsBusy) {
                qCWarning(MLVoiceLog).noquote() << "MLVOICE tts error" << _tts->errorString();
                _ttsBusy = false;
                if (_fileIdx == 0x7fff) _finishItem();
            }
        });
        qCWarning(MLVoiceLog).noquote() << "MLVOICE tts engine" << _tts->engine() << _tts->locale().name();
    }
    return _tts;
}

void MLVoice::_stopSink()
{
    if (_tts && _ttsBusy) {
        _ttsBusy = false;
        _tts->stop(QTextToSpeech::BoundaryHint::Immediate);
    }
    ++_clipGen;
    if (_sink) {
        QAudioSink *s = _sink;
        _sink = nullptr;
        s->disconnect(this);
        s->stop();
        s->deleteLater();
    }
    if (_buf) {
        _buf->close();
        _buf->deleteLater();
        _buf = nullptr;
    }
}

bool MLVoice::_startClip(const QString &file)
{
    _stopSink();
    const QAudioDevice dev = QMediaDevices::defaultAudioOutput();
    if (dev.isNull()) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE no audio output — clip skipped" << QFileInfo(file).fileName();
        return false;
    }
    QFile f(file);
    if (!f.open(QIODevice::ReadOnly) || f.size() > 16 * 1024 * 1024) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE error (cannot read)" << file;
        return false;
    }
    QVector<float> samples;
    int ch = 0, rate = 0;
    if (!decodeWav(f.readAll(), samples, ch, rate) || samples.isEmpty()) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE error (not a PCM WAV)" << file;
        return false;
    }
    QAudioFormat fmt = dev.preferredFormat();
    if (!fmt.isValid() || fmt.sampleRate() <= 0) {
        fmt.setSampleRate(rate);
        fmt.setChannelCount(ch);
        fmt.setSampleFormat(QAudioFormat::Int16);
    }
    if (!dev.isFormatSupported(fmt)) {
        QAudioFormat alt = fmt;
        alt.setSampleFormat(QAudioFormat::Int16);
        if (dev.isFormatSupported(alt)) fmt = alt;
    }
    _pcm = convertPcm(samples, ch, rate, fmt);
    // a little silence at the end: the output still has the last samples buffered when the sink goes idle
    _pcm.append(QByteArray(static_cast<qsizetype>(fmt.bytesForDuration(80000)), fmt.sampleFormat() == QAudioFormat::UInt8 ? char(0x80) : char(0)));
    _buf = new QBuffer(&_pcm, this);
    _buf->open(QIODevice::ReadOnly);
    _sink = new QAudioSink(dev, fmt, this);
    _sink->setVolume(_volume);
    _sinkDevId = dev.id();
    _clipMs = fmt.durationForBytes(static_cast<qint32>(_pcm.size())) / 1000;
    _clipStart.start();
    const int gen = ++_clipGen;
    connect(_sink, &QAudioSink::stateChanged, this, [this, gen](QAudio::State st) {
        if (!_sink || _fileIdx < 0 || gen != _clipGen) return;
        if (st == QAudio::IdleState) {
            // all data handed to the output; let the device play out what it still holds. v1.3.18: the sink can
            // read the whole clip into the output's buffer almost at once (Windows) — wait for the clip's own
            // length, not a fixed 120 ms, or the clip is cut ("관제시…")
            const qint64 left = _clipMs - _clipStart.elapsed();
            const int wait = static_cast<int>(qBound(qint64(120), left + 150, qint64(12000)));
            QTimer::singleShot(wait, this, [this, gen]() { if (gen == _clipGen) _playFile(); });
        } else if (st == QAudio::StoppedState && _sink->error() != QAudio::NoError) {
            qCWarning(MLVoiceLog).noquote() << "MLVOICE error (audio output)" << int(_sink->error());
            QTimer::singleShot(0, this, [this, gen]() { if (gen == _clipGen) _playFile(); });
        }
    });
    _sink->start(_buf);
    if (_sink->error() != QAudio::NoError) {
        qCWarning(MLVoiceLog).noquote() << "MLVOICE error (audio start)" << int(_sink->error());
        _stopSink();
        return false;
    }
    return true;
}

void MLVoice::_playFile()
{
    _guard.stop();
    if (_fileIdx < -1) return;
    _fileIdx++;
    while (_fileIdx < _cur.files.size()) {
        if (_startClip(_cur.files[_fileIdx])) {
            _guard.start(static_cast<int>(qMax<qint64>(12000, _clipMs + 4000)));
            return;
        }
        _fileIdx++;
    }
    _stopSink();
    _finishItem();
}

void MLVoice::_finishItem()
{
    _guard.stop();
    _fileIdx = -1;
    _ttsBusy = false;
    qCWarning(MLVoiceLog).noquote() << "MLVOICE done" << _cur.id;
    _speakingId.clear();
    _next();
}

void MLVoice::stop()
{
    _queue.clear();
    _guard.stop();
    _fileIdx = -1;
    _stopSink();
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

void MLVoice::_setTtsStatus(const QString &st)
{
    if (st == _ttsStatus) return;
    _ttsStatus = st;
    qCWarning(MLVoiceLog).noquote() << "MLVOICE tts status" << st;
    emit ttsStatusChanged();
}

// ---------------------------------------------------------------------------------------------------------
// v1.3.44 callouts from what the vehicle reports
//  * descending to land (land / return / precision land mode, sinking faster than 0.3 m/s): 10, 5, 2 m above
//    the take-off point, once each per descent. The FC's own altitude above home — not height above the ground
//    under the vehicle — so the phrase says "고도" and the screen shows the same value.
//  * battery: 50 % and 30 % once each per flight, with the FC's remaining-time estimate when it sends one.
// ---------------------------------------------------------------------------------------------------------
static const int kAltCallouts[] = {10, 5, 2};
static const int kBattCallouts[] = {50, 30};

void MLVoice::_callouts(Vehicle *v)
{
    if (!_vs.contains(v)) return;
    VState &st = _vs[v];
    const int id = v->id();
    // altitude
    const double alt = v->altitudeRelative()->rawValue().toDouble();
    const double climb = v->climbRate()->rawValue().toDouble();
    const QString m = v->flightMode();
    const bool landingMode = m == v->landFlightMode() || m == v->rtlFlightMode() || m == v->smartRTLFlightMode()
                             || m.contains(QLatin1String("Precision Land"), Qt::CaseInsensitive) || m.contains(QLatin1String("Land"), Qt::CaseInsensitive);
    // a mission's own landing step (MAV_CMD_NAV_LAND = 21 / VTOL land 85) flown in mission mode
    bool missionLand = false;
    if (m == v->missionFlightMode() && v->missionManager()) {
        const auto &items = v->missionManager()->missionItems();
        const int ci = v->missionManager()->currentIndex();
        if (ci >= 0 && ci < items.size()) missionLand = items[ci]->command() == 21 || items[ci]->command() == 85;
    }
    if (!v->flying() || !qIsFinite(alt) || alt > kAltCallouts[0] + 3) {
        st.altNext = 0;                         // reset above 13 m and on the ground
    } else if ((landingMode || missionLand) && climb < -0.3 && qIsFinite(st.lastAlt)) {
        while (st.altNext < int(sizeof(kAltCallouts) / sizeof(int)) && alt <= kAltCallouts[st.altNext]) {
            const int a = kAltCallouts[st.altNext];
            // crossed just now (not already far below when the descent was first seen)
            if (st.lastAlt > a && alt > a - 3) event(QStringLiteral("alt_%1").arg(a), id);
            st.altNext++;
        }
    }
    st.lastAlt = alt;
    // battery
    if (v->batteries()->count() > 0) {
        FactGroup *b = qobject_cast<FactGroup *>(v->batteries()->get(0));
        Fact *pf = b ? b->getFact(QStringLiteral("percentRemaining")) : nullptr;
        const double pct = pf ? pf->rawValue().toDouble() : qQNaN();
        if (!v->armed()) {
            st.battNext = 0;                    // a new flight (battery swapped) starts over
        } else if (qIsFinite(pct) && pct > 0 && qIsFinite(st.lastPct)) {
            while (st.battNext < int(sizeof(kBattCallouts) / sizeof(int)) && pct <= kBattCallouts[st.battNext]) {
                const int p = kBattCallouts[st.battNext];
                if (st.lastPct > p) {
                    Fact *tf = b->getFact(QStringLiteral("timeRemaining"));
                    const double secs = tf ? tf->rawValue().toDouble() : 0;
                    const QString head = QStringLiteral("batt_%1").arg(p);
                    const QString headN = head + QLatin1Char('@') + QString::number(id);
                    const int mins = qIsFinite(secs) && secs >= 60 && secs < 100 * 60 ? int(secs / 60) : -1;
                    QStringList parts{_phrases.contains(headN) ? headN : head};
                    QString text = _phrases.value(parts.first()).text;
                    if (mins > 0) {
                        parts << QStringLiteral("w_time_left") << QStringLiteral("num_%1").arg(mins) << QStringLiteral("w_min");
                        text += QLatin1Char(' ') + tr("남은 비행 시간 약 %1분 정도입니다.").arg(mins);
                    }
                    if (!_muted.contains(QStringLiteral("battery"))) sayParts(head, parts, 1, text, id, true);
                }
                st.battNext++;
            }
        }
        st.lastPct = pct;
    }
}

void MLVoice::_paramWritten(Vehicle *v, const QString &name, bool ok)
{
    (ok ? _paramOk : _paramFail)[v] << name;
    QTimer *t = _paramTimer.value(v);
    if (!t) {
        t = new QTimer(this);
        t->setSingleShot(true);
        t->setInterval(1200);             // one announcement for a batch of writes (a page saves several at once)
        connect(t, &QTimer::timeout, this, [this, v]() {
            const QStringList okl = _paramOk.take(v), bad = _paramFail.take(v);
            if (!_vs.contains(v)) return;
            const int id = v->id();
            if (!bad.isEmpty()) {
                event(QStringLiteral("param_fail"), id);
            } else if (!okl.isEmpty()) {
                bool orient = false;
                for (const QString &n : okl) {
                    if (n == QLatin1String("SENS_BOARD_ROT") || (n.startsWith(QLatin1String("CAL_MAG")) && n.endsWith(QLatin1String("_ROT")))
                        || n == QLatin1String("AHRS_ORIENTATION") || n.startsWith(QLatin1String("COMPASS_ORIENT"))) orient = true;
                }
                event(orient ? QStringLiteral("orient_saved") : QStringLiteral("param_saved"), id);
            }
        });
        _paramTimer.insert(v, t);
    }
    t->start();
}
