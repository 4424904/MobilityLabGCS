#pragma once
// Voice guidance (v1.3). Plays prepared announcements — never synthesises voices at run time:
//   "system" voice  QGC's text-to-speech (AudioOutput, the OS voice) with the phrase text
//   voice pack      a folder of WAV clips (voicepack.json + <id>.wav / <id>@<n>.wav), played with
//                   QAudioSink (v1.3.1); registered packs are copied to the app data folder
// One announcement at a time, ordered by level; an emergency (level 4) stops whatever is playing and
// drops queued lower-level announcements; the same announcement is not repeated within a hold-off.
// Only reacts to events reported by the GCS (vehicle telemetry, ACACT, alerts); it never sends
// anything to a vehicle and does no work on the flight-control / ACACT paths (UI thread, idle unless
// speaking).
#include <QtCore/QElapsedTimer>
#include <QtCore/QHash>
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QStringList>
#include <QtCore/QTimer>
#include <QtCore/QVariantList>
#include <QtCore/QVariantMap>

class QAudioSink;
class QBuffer;
class QMediaDevices;
class Vehicle;

class QTextToSpeech;

class MLVoice : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool         enabled     READ enabled    WRITE setEnabled    NOTIFY settingsChanged)
    Q_PROPERTY(QString      lastAlertText READ lastAlertText NOTIFY lastAlertChanged)   // v1.3.19
    Q_PROPERTY(bool         hasLastAlert  READ hasLastAlert  NOTIFY lastAlertChanged)
    Q_PROPERTY(bool         general     READ general    WRITE setGeneral    NOTIFY settingsChanged)
    Q_PROPERTY(bool         acact       READ acact      WRITE setAcact      NOTIFY settingsChanged)
    Q_PROPERTY(double       volume      READ volume     WRITE setVolume     NOTIFY settingsChanged)
    Q_PROPERTY(QString      pack        READ pack       WRITE setPack       NOTIFY settingsChanged)
    Q_PROPERTY(QVariantList packs       READ packs                          NOTIFY packsChanged)
    Q_PROPERTY(QString      packDir     READ packDir                        CONSTANT)
    Q_PROPERTY(bool         demo        READ demo       WRITE setDemo       NOTIFY demoChanged)
    Q_PROPERTY(QString      speaking    READ speaking                       NOTIFY speakingChanged)
    // v1.3.16: "" (not checked yet) / "ok" / "noKorean" (no Korean voice on this PC) / "noEngine" (no speech engine)
    Q_PROPERTY(QString      ttsStatus   READ ttsStatus                      NOTIFY ttsStatusChanged)
    Q_PROPERTY(QVariantList phrases     READ phrases                        CONSTANT)
    /// while a voice pack is in use: silence QGC's own English announcements (flight mode, armed, …)
    Q_PROPERTY(bool         muteQgc     READ muteQgc    WRITE setMuteQgc    NOTIFY settingsChanged)
    /// v1.3.4: announcement topics the operator can switch one by one [{key, title, en, safety}]
    Q_PROPERTY(QVariantList topics      READ topics                         CONSTANT)
    /// keys of the topics switched off
    Q_PROPERTY(QStringList  mutedTopics READ mutedTopics                    NOTIFY settingsChanged)
public:
    explicit MLVoice(QObject *parent = nullptr);
    ~MLVoice() override;

    bool enabled() const { return _enabled; }
    bool general() const;
    bool acact() const { return !_muted.contains(QStringLiteral("acact")); }
    QVariantList topics() const;
    QStringList mutedTopics() const { return _muted; }
    /// topic key of a phrase id ("mode", "battery" …); alerts without a phrase belong to "danger"
    static QString topicOf(const QString &id);
    Q_INVOKABLE bool topicOn(const QString &key) const { return !_muted.contains(key); }
    Q_INVOKABLE void setTopic(const QString &key, bool on);
    Q_INVOKABLE void setAllTopics(bool on);
    double volume() const { return _volume; }
    QString pack() const { return _pack; }
    QVariantList packs() const { return _packs; }
    QString packDir() const;
    bool demo() const { return _demo; }
    QString speaking() const { return _speakingId; }
    QVariantList phrases() const { return _phraseList; }
    bool muteQgc() const { return _muteQgc; }
    void setMuteQgc(bool v);

    void setEnabled(bool v);
    void setGeneral(bool v);
    void setAcact(bool v);
    void setVolume(double v);
    void setPack(const QString &id);
    void setDemo(bool v);

    /// a GCS event: phrase id (phrases.json) and the vehicle's system id (0 = none)
    Q_INVOKABLE void event(const QString &id, int sysid = 0);
    /// an alert of the alert centre: its key (link3, bat2, pairD1D2 …), level 1–4, spoken title, vehicle
    Q_INVOKABLE void alert(const QString &key, int level, const QString &text, int sysid = 0);
    /// play one phrase now regardless of the on/off switches (settings preview)
    Q_INVOKABLE void preview(const QString &id, int sysid = 0);
    Q_INVOKABLE void stop();
    // v1.3.19 voice assist: several recorded parts in one announcement; replay the last warning
    Q_INVOKABLE void sayParts(const QString &key, const QStringList &parts, int level, const QString &text, int sysid = 0, bool force = true);
    Q_INVOKABLE bool replayLast();
    // v1.3.42: step guidance (sensor calibration): the phrases in order as one announcement, spoken at once
    // (no hold-off); a newer guidance replaces one still waiting. Callers speak only on the FC's own messages.
    Q_INVOKABLE void guide(const QStringList &ids, int level = 1);
    // true when this phrase can be spoken in the current voice (no pack = system voice, or the pack has the clip)
    Q_INVOKABLE bool canSay(const QString &id) const { return _packPath.isEmpty() || _packFiles.contains(id); }
    // v1.3.44 flight-mode switch check (setup page): "스위치 N단." + that slot's mode, as the FC reports the switch
    Q_INVOKABLE void modeSwitch(int position, const QString &modeName);
    QString lastAlertText() const { return _lastAlert.text.isEmpty() ? _lastAlert.id : _lastAlert.text; }
    bool hasLastAlert() const { return !_lastAlert.files.isEmpty() || !_lastAlert.text.isEmpty(); }
    /// copy a voice pack folder (with voicepack.json) into the app's voice pack folder; returns "" or an error
    Q_INVOKABLE QString registerPack(const QString &folder);
    Q_INVOKABLE void rescan();

signals:
    void settingsChanged();
    void lastAlertChanged();
    void packsChanged();
    void demoChanged();
    void speakingChanged();
    void ttsStatusChanged();

private:
    struct Item {
        QString id;          // phrase id (for logs / hold-off)
        QStringList files;   // clips to play in order (pack)
        QString text;        // spoken by the system voice when there are no clips
        int level = 0;
        QString slot;        // "mode@<sysid>": a newer mode announcement replaces a waiting one
        qint64 queuedAt = 0; // ms on _clock; ordinary announcements left waiting too long are dropped
    };
    struct Phrase {
        QString text;
        int level = 0;
        QString group;
        QString en;
    };

    void _loadPhrases();
    void _save();
    void _enqueue(const QString &id, int sysid, int level, const QString &fallbackText, bool force);
    void _modeChanged(Vehicle *v, const QString &prev, const QString &mode);
    QString _clip(const QString &id, int sysid) const;
    void _next();
    void _insert(Item it);
    void _playFile();
    void _finishItem();
    void _applyQgcMute();
    void _attach(Vehicle *v);
    void _detach(Vehicle *v);
    void _pollVehicles();
    void _callouts(Vehicle *v);   // v1.3.44 landing altitude and battery step callouts
    void _paramWritten(Vehicle *v, const QString &name, bool ok);   // v1.3.44 parameter save result
    QHash<Vehicle *, QStringList> _paramOk;
    QHash<Vehicle *, QStringList> _paramFail;
    QHash<Vehicle *, QTimer *> _paramTimer;

    struct VState {
        QString mode;
        bool flying = false;
        bool armed = false;
        bool gpsOk = false;
        bool lost = false;
        bool reachedLast = false;
        int index = -1;
        QString modeSaid;    // last flight mode announced (no repeat of the same mode)
        // v1.3.44 callouts
        double lastAlt = qQNaN();   // altitude above home at the previous poll [m]
        int altNext = 0;            // index into kAltCallouts still to be said while descending
        int battNext = 0;           // index into kBattCallouts still to be said
        double lastPct = qQNaN();
        // v1.3.46 parameters being loaded after the link came up
        qint64 seenAt = -1;          // ms on _clock when first polled
        bool paramLoadingSaid = false;
        bool paramReady = false;
    };
    QHash<Vehicle *, VState> _vs;
    QTimer _poll;
    bool _muteQgc = true;
    bool _qgcMutedByUs = false;

    bool _enabled = true;
    QStringList _muted;                         // topics switched off (v1.3.4; replaces general / acact)
    double _volume = 0.9;
    QString _pack = QStringLiteral("system");
    bool _demo = false;

    QHash<QString, Phrase> _phrases;
    QVariantList _phraseList;
    QVariantList _packs;
    QString _packPath;                          // folder of the selected pack ("" = system voice)
    QHash<QString, QString> _packFiles;         // phrase id → absolute wav path

    QList<Item> _queue;
    Item _cur;
    Item _lastAlert;          // v1.3.19: the last warning (level >= 2), for "다시 듣기"
    int _fileIdx = -1;
    QString _speakingId;
    QHash<QString, qint64> _lastSaid;           // id@sysid → ms
    QElapsedTimer _clock;
    QElapsedTimer _demoEnded;
    // v1.3.1: clips play through a QAudioSink made for each clip (QSoundEffect crashed on Windows PCs with
    // no / changing audio output); the WAV is decoded and converted to the output device's own format
    QAudioSink *_sink = nullptr;
    // v1.3.18: the clip's length and when it started, so the clip is not stopped before the output has played it
    // (Windows outputs can hold a second or more of audio after the sink has read everything), and the output the
    // sink was opened on (Windows reports "outputs changed" also when nothing changed for the default output)
    qint64 _clipMs = 0;
    QElapsedTimer _clipStart;
    QByteArray _sinkDevId;
    QBuffer *_buf = nullptr;
    QByteArray _pcm;
    QMediaDevices *_devices = nullptr;
    int _clipGen = 0;                            // stale queued callbacks of an earlier clip are ignored
    void _stopSink();
    bool _startClip(const QString &file);
    QTimer _guard;                              // a clip that never reports its end is skipped
    bool _eventAlert = false;   // v1.3.15: the next _enqueue is an RC/link event (short hold)
    // v1.3.15 own speech engine for text announcements
    QTextToSpeech *_tts = nullptr;
    bool _ttsBusy = false;
    bool _ttsFailed = false;
    QTextToSpeech *_ttsEngine();
    QString _ttsStatus;
    void _setTtsStatus(const QString &st);
public:
    QString ttsStatus() const { return _ttsStatus; }
private:
};
