#pragma once
// v1.3.1 crash and session records.
//  - every run writes a session log (warnings and errors from all of the GCS, MobilityLab messages)
//    to <AppData>/Logs (portable: data/Logs), the 10 newest are kept
//  - a crash (Windows: unhandled exception, abort; Linux: SIGSEGV/SIGBUS/SIGILL/SIGFPE/SIGABRT) writes
//    crash-<time>.txt (exception, address, module + offset of each stack frame, last log lines) and on
//    Windows a minidump crash-<time>.dmp, then lets the process end as before
//  - a marker file tells the next start that the previous run did not end normally (crash, forced end,
//    power loss); the GCS then shows it once with the record and an offer to restore the mission
// Nothing here changes how the GCS runs; it only records.
#include <QtCore/QObject>
#include <QtCore/QString>
#include <QtCore/QVariantMap>

class MLCrash : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool previousAbnormal READ previousAbnormal NOTIFY changed)
    Q_PROPERTY(QString previousStart READ previousStart NOTIFY changed)
    Q_PROPERTY(QString previousVersion READ previousVersion NOTIFY changed)
    Q_PROPERTY(QString crashSummary READ crashSummary NOTIFY changed)
    Q_PROPERTY(QString crashFile READ crashFile NOTIFY changed)
    Q_PROPERTY(QString previousLogTail READ previousLogTail NOTIFY changed)
    Q_PROPERTY(QString logDir READ logDir CONSTANT)
    Q_PROPERTY(QString sessionLog READ sessionLog CONSTANT)
    Q_PROPERTY(QVariantList records READ records NOTIFY changed)
public:
    explicit MLCrash(QObject *parent = nullptr);
    ~MLCrash() override;

    /// install the handlers as early as possible (called once from the plugin constructor)
    static void install();
    static MLCrash *instance();

    bool previousAbnormal() const { return _prevAbnormal; }
    QString previousStart() const { return _prevStart; }
    QString previousVersion() const { return _prevVersion; }
    QString crashSummary() const { return _crashSummary; }
    QString crashFile() const { return _crashFile; }
    QString previousLogTail() const { return _prevLogTail; }
    QString logDir() const;
    QString sessionLog() const;
    QVariantList records() const;

    Q_INVOKABLE void dismiss();                 ///< the notice was read (it is not shown again)
    Q_INVOKABLE void openLogDir() const;
    Q_INVOKABLE QString readFile(const QString &path, int maxBytes = 60000) const;
    /// CI only: crash on purpose to test the recorder (MLGCS_CRASH_SELFTEST)
    Q_INVOKABLE void selfTestCrash();

signals:
    void changed();

private:
    void _examinePrevious();
    bool _prevAbnormal = false;
    QString _prevStart;
    QString _prevVersion;
    QString _crashSummary;
    QString _crashFile;
    QString _prevLogTail;
};
