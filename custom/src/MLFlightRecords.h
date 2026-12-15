// MobilityLab GCS — flight records (v1.2)
//
// Every flight is recorded, whether or not the ACACT guard runs: from the first arm until every
// vehicle has been disarmed for 20 s. Twice a second, for every connected vehicle, what QGC
// received (position, altitudes, speeds, attitude, battery, GNSS, link state, mode, arming) and the
// guard's phase for that vehicle. Alerts and operator events are added as they happen.
//
//   <base>/Flights/<stamp>/   real flights and SITL (kind "field" / "sim", from the declared operating mode)
//   <base>/Demo/<stamp>/      the built-in demo — kept apart, never listed with real flights by default
//       meta.json    kind, GCS version, vehicles (type, firmware), missions, guard log, user fields
//       track.csv    2 Hz samples
//       events.csv   alerts (raised / cleared), modes, arming, operator events
//
// Analysis and reports use only what is in these files; anything not recorded is reported as
// "미기록" (not recorded), never estimated. Nothing here sends anything to a vehicle.
#pragma once

#include <QtCore/QElapsedTimer>
#include <QtCore/QFile>
#include <QtCore/QObject>
#include <QtCore/QHash>
#include <QtPositioning/QGeoCoordinate>
#include <limits>
#include <QtCore/QPointer>
#include <QtCore/QString>
#include <QtCore/QTimer>
#include <QtCore/QVariantList>
#include <QtCore/QVariantMap>
#include <QtCore/QVector>

class MLAcactRuntime;
class MLDemo;
class QPainter;
class QRectF;

class MLFlightRecords : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool         recording   READ recording   NOTIFY recordingChanged)
    Q_PROPERTY(QString      current     READ current     NOTIFY recordingChanged)
    Q_PROPERTY(QString      baseDir     READ baseDir     WRITE setBaseDir NOTIFY baseDirChanged)
    Q_PROPERTY(QVariantList records     READ records     NOTIFY recordsChanged)
    Q_PROPERTY(bool         loaded      READ loaded      NOTIFY loadedChanged)
    Q_PROPERTY(QString      stamp       READ stamp       NOTIFY loadedChanged)
    Q_PROPERTY(QVariantMap  meta        READ meta        NOTIFY loadedChanged)
    Q_PROPERTY(QVariantList vehicles    READ vehicles    NOTIFY loadedChanged)   // per vehicle: metrics + series
    Q_PROPERTY(QVariantList pairs       READ pairs       NOTIFY loadedChanged)   // per pair: min separation + series
    Q_PROPERTY(QVariantList events      READ events      NOTIFY loadedChanged)
    Q_PROPERTY(QVariantMap  summary     READ summary     NOTIFY loadedChanged)
    Q_PROPERTY(double       duration    READ duration    NOTIFY loadedChanged)
    Q_PROPERTY(QVariantMap  extent      READ extent      NOTIFY loadedChanged)   // latMin latMax lonMin lonMax altMax
    /// live AGL per vehicle: "sysid" → {agl, terrain, age}; present only while a terrain height for the
    /// vehicle's current position is known (QGC terrain database, < 30 s old) — never a made-up 0
    Q_PROPERTY(QVariantMap  agl         READ agl         NOTIFY aglChanged)
    /// v1.3.13: analysis of a flight-controller log (.ulg / .bin) — attached to the loaded record
    /// (saved as fclog.json next to it) or, with no record loaded, on its own; see MLFcLog
    Q_PROPERTY(QVariantMap  fcLog       READ fcLog       NOTIFY fcLogChanged)
    // v1.3.14: 비행로그기록부 (.xlsx) — one workbook, a row per vehicle per flight
    Q_PROPERTY(QString      ledgerPath  READ ledgerPath  WRITE setLedgerPath NOTIFY ledgerPathChanged)

public:
    explicit MLFlightRecords(QObject *parent = nullptr);
    void attach(MLAcactRuntime *guard, MLDemo *demo);

    bool recording() const { return _rec; }
    QString current() const { return _rec ? _curStamp : QString(); }
    QString baseDir() const;
    void setBaseDir(const QString &dir);
    QVariantList records() const { return _records; }
    bool loaded() const { return !_stamp.isEmpty(); }
    QString stamp() const { return _stamp; }
    QVariantMap meta() const { return _meta; }
    QVariantList vehicles() const { return _vehV; }
    QVariantList pairs() const { return _pairV; }
    QVariantList events() const { return _evV; }
    QVariantMap summary() const { return _summary; }
    double duration() const { return _duration; }
    QVariantMap extent() const { return _extent; }
    QVariantMap agl() const;
    QVariantMap fcLog() const { return _fc; }

    /// list records: kind "" = real + SITL, "demo", "all"; text matches name, purpose, site, operator, notes, vehicles
    Q_INVOKABLE void refresh(const QString &kind = QString(), const QString &text = QString());
    Q_INVOKABLE bool load(const QString &stamp);
    Q_INVOKABLE void unload();
    /// user fields: title, purpose, site, operator, notes, judgement ("pass" | "fail" | "hold" | ""), judgementNote
    Q_INVOKABLE bool setUserFields(const QString &stamp, const QVariantMap &fields);
    /// replay: every vehicle at time t (seconds from the start)
    Q_INVOKABLE QVariantList stateAt(double t) const;
    /// replay tracks: per vehicle {sysid, id, points [[t, lat, lon, alt, own]] (1 Hz), path [QGeoCoordinate] (armed part)}
    Q_INVOKABLE QVariantList geoTracks() const;
    /// add an event to the running record (alerts, operator actions). level 0 info … 4 emergency
    Q_INVOKABLE void event(int level, const QString &source, const QString &text, int sysid = 0);
    Q_INVOKABLE QString exportCsv(const QString &path = QString());
    Q_INVOKABLE QString exportPdf(const QString &path = QString());
    Q_INVOKABLE QString recordDir(const QString &stamp) const;
    /// analyses a PX4 .ulg / ArduPilot .bin file (path or file:// URL); attached to the loaded record if any
    Q_INVOKABLE QVariantMap analyzeFcLog(const QString &pathOrUrl);
    /// removes the analysis attached to the loaded record (or the stand-alone one)
    Q_INVOKABLE void clearFcLog();
    /// PDF of the FC log analysis alone ("" = default path under the record folder)
    Q_INVOKABLE QString exportFcPdf(const QString &path = QString());

    QString ledgerPath() const;
    void setLedgerPath(const QString &path);
    // flights of a record → {rows, common, kind, saved, hasFc, path, exists}
    Q_INVOKABLE QVariantMap ledgerDraft(const QString &stamp);
    // writes the rows marked include, with the common fields (사업명 … 특별비행) applied to each
    Q_INVOKABLE QVariantMap ledgerSave(const QString &stamp, const QVariantList &rows, const QVariantMap &common);
    Q_INVOKABLE bool openLedger();
    Q_INVOKABLE bool openFolder(const QString &path);
    Q_INVOKABLE QString reportPdfFor(const QString &stamp);

signals:
    void recordingChanged();
    void baseDirChanged();
    void recordsChanged();
    void loadedChanged();
    void aglChanged();
    void fcLogChanged();
    void ledgerPathChanged();
    void flightEnded(const QString &stamp, const QString &kind, int flights);   // a record closed with ≥1 takeoff→landing

private:
    struct Row {
        float t, lat, lon, alt, amsl, agl, gs, vs, hdg, roll, pitch, pct, volt, hdop;
        qint8 fix, sats;
        quint8 lost, armed, own;
        QString mode;
    };
    struct Veh {
        int sysid = 0;
        QVector<Row> rows;
    };

    struct Terr {
        QGeoCoordinate at;          // where the terrain height was asked
        double h = std::numeric_limits<double>::quiet_NaN();
        qint64 okMs = 0;            // when it was last received successfully
        qint64 askMs = 0;
        bool pending = false;
    };
    QHash<int, Terr> _terr;
    void _terrainTick();
    double _aglOf(int sysid, double amsl, const QGeoCoordinate &pos) const;

    void _tick();
    void _start();
    void _stop();
    QString _kindNow() const;
    QVariantMap _vehicleInfo() const;
    void _writeMeta(const QString &dir, const QVariantMap &m) const;
    QVariantMap _readMeta(const QString &dir) const;
    void _compute();
    void _drawMap(QPainter &p, const QRectF &rc) const;
    void _drawChart(QPainter &p, const QRectF &rc, int what) const;

    QPointer<MLAcactRuntime> _guard;
    QPointer<MLDemo> _demo;
    QTimer _timer;
    QElapsedTimer _clock;
    bool _rec = false;
    QString _curStamp, _curDir, _curKind;
    QFile _track, _events;
    double _lastArmed = 0;
    QVariantMap _curVeh;

    QVariantList _records;
    QString _stamp, _dir;
    QVariantMap _meta, _summary, _extent;
    QVariantMap _fc;            // FC log analysis (MLFcLog::analyze)
    bool _pdfFcOnly = false;    // exportPdf() draws only the FC log analysis
    QVariantList _vehV, _pairV, _evV;
    QVector<Veh> _veh;
    double _duration = 0;
};
