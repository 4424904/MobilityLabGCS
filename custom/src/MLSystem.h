// MobilityLab GCS — product services (v1.2): settings backup / restore, diagnostic report,
// abnormal-exit detection, update check with integrity verification.
//
// Nothing here touches a vehicle. The update is only offered: the operator decides, the download
// is verified against the release's SHA256SUMS.txt, and installing is refused while any vehicle is
// armed. User data (settings, missions, records, logs) live outside the program folder and are kept
// by the installer.
#pragma once

#include <QtCore/QObject>
#include <QtCore/QString>
#include <QtCore/QVariantMap>

class QNetworkAccessManager;
class QNetworkReply;

class MLSystem : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool         previousCrash   READ previousCrash  CONSTANT)          // last session did not end normally
    Q_PROPERTY(QString      updateState     READ updateState    NOTIFY updateChanged) // idle · checking · none · available · downloading · verified · failed
    Q_PROPERTY(QString      updateText      READ updateText     NOTIFY updateChanged)
    Q_PROPERTY(QString      latestVersion   READ latestVersion  NOTIFY updateChanged)
    Q_PROPERTY(QString      releaseUrl      READ releaseUrl     NOTIFY updateChanged)
    Q_PROPERTY(double       progress        READ progress       NOTIFY updateChanged)

public:
    explicit MLSystem(QObject *parent = nullptr);
    ~MLSystem() override;

    bool previousCrash() const { return _prevCrash; }
    QString updateState() const { return _state; }
    QString updateText() const { return _text; }
    QString latestVersion() const { return _latest; }
    QString releaseUrl() const { return _releaseUrl; }
    double progress() const { return _progress; }

    /// copies every setting (QGC + MobilityLab: layouts, favourites, profiles, preferences) to an .ini file
    Q_INVOKABLE QString backupSettings(const QString &path = QString());
    /// reads such a file back; takes effect after a restart. Returns "" or the reason it failed.
    Q_INVOKABLE QString restoreSettings(const QString &path);
    /// a text report for support: versions, OS, graphics, folders, settings (secrets removed), crash flag
    Q_INVOKABLE QString writeDiagnostics(const QString &path = QString());
    Q_INVOKABLE QString dataDir() const;

    /// GitHub releases of this product (public API, no key)
    Q_INVOKABLE void checkForUpdate();
    /// Windows: download the newer installer and verify its SHA256 against SHA256SUMS.txt
    Q_INVOKABLE void downloadUpdate();
    /// run the verified installer and close the GCS — refused while any vehicle is armed
    Q_INVOKABLE QString installUpdate();

    // v1.3.11 connection helper (waiting screen): what the PC sees on its serial ports and why it does not connect
    /// every serial port: port, location, desc, maker, vidpid, board (name QGC knows it by, "" = not recognised),
    /// kind (fc · radio · gps · other), boot (bootloader), linked (a link is open on it)
    Q_INVOKABLE QVariantList serialPorts() const;
    /// auto-connect switches of the Application Settings: pixhawk · sik · udp
    Q_INVOKABLE QVariantMap autoConnectState() const;
    /// turns auto-connect for USB flight controllers, SiK radios and UDP back on
    Q_INVOKABLE void enableAutoConnect();
    /// opens a MAVLink serial link on one port by hand ("" = started; else the reason)
    Q_INVOKABLE QString connectSerial(const QString &location, int baud);
    // v1.3.24 연결 관리: the links this GCS has open, which vehicles come in on each, and closing one.
    // Closing an auto-connected link also pauses that kind of auto-connect (otherwise it would reopen within a
    // second); [자동 연결 다시 켜기] / reconnectAuto() turns it back on.
    Q_INVOKABLE QVariantList activeLinks() const;
    Q_INVOKABLE QString disconnectLinkNamed(const QString &name);
    Q_INVOKABLE void reconnectAuto() { enableAutoConnect(); }

    static int compareVersions(const QString &a, const QString &b);

signals:
    void updateChanged();

private:
    void _set(const QString &state, const QString &text);
    void _markClean();

    QNetworkAccessManager *_nam = nullptr;
    bool _prevCrash = false;
    QString _state = QStringLiteral("idle"), _text, _latest, _releaseUrl, _assetUrl, _assetName, _sumsUrl, _file;
    double _progress = 0;
};
