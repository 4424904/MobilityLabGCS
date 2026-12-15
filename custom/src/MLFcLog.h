// MobilityLab GCS — flight-controller log analysis (v1.3.13)
//
// Reads the log the flight controller wrote to its SD card — PX4 ULog (.ulg) or ArduPilot DataFlash
// (.bin) — and reports what only that log can show: vibration and IMU clipping, motor output
// saturation and imbalance, battery sag, GNSS quality, estimator (EKF) innovation test ratios, CPU
// load and the controller's own warnings and errors.
//
// Read-only: the file is parsed in memory, nothing is sent to a vehicle. Every number comes from the
// log; a quantity the log does not contain is reported as "미기록" (not recorded), never estimated.
// Thresholds and where they come from are part of each finding's text.
#pragma once

#include <QtCore/QHash>
#include <QtCore/QString>
#include <QtCore/QStringList>
#include <QtCore/QVariantList>
#include <QtCore/QVariantMap>
#include <QtCore/QVector>

class MLFcLog
{
public:
    struct Series {
        QVector<double> t;   // seconds from the start of the log
        QVector<double> v;
    };

    /// parses and analyses one log. Returns a map:
    ///   ok, error, format ("ulog" | "dataflash"), file, fileSize, firmware, board, startUtc (ISO, "" if unknown),
    ///   duration (s), armedTime (s), flightTime (s), metrics {…}, findings [{level 0 ok·1 caution·2 problem,
    ///   title, detail, action}], messages [{t, level, text}], series {vib, motors, battery, alt} for charts
    static QVariantMap analyze(const QString &path);

    // ---- below: used by analyze(); public for the test tool ----
    QString error;
    QString format;
    QString firmware;
    QString board;
    qint64 startUtcUs = 0;          // 0 = unknown
    double duration = 0;
    QHash<QString, Series> series;  // "topic.field" (ULog: multi-instance n>0 → "topic#n.field")
    QVariantList messages;          // {t, level 0..7 (syslog: 0 emerg … 3 err, 4 warn, 6 info), text}
    QHash<QString, double> params;  // initial parameter values

    bool parseULog(const uchar *d, qint64 n);
    bool parseDataFlash(const uchar *d, qint64 n);
    QVariantMap report(const QString &path, qint64 size) const;

private:
    const Series *_s(const QString &key) const;
    const Series *_first(const QStringList &keys) const;
};
