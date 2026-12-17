#pragma once

#include <QtCore/QElapsedTimer>
#include <QtCore/QHash>
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QTimer>
#include <QtCore/QVariantList>

class LinkInterface;
#include "MAVLinkLib.h"

// v1.3.15: multi-vehicle connection diagnosis, read-only (watches MAVLink traffic, never sends).
//
//  1. Two flight controllers with the SAME SYSID (both PX4 X500 ship as MAV_SYS_ID 1). QGC then merges them
//     into one vehicle: telemetry alternates between the two aircraft, parameters and missions mix, commands
//     reach both. Detected from each FC's boot clock (ATTITUDE.time_boot_ms): one FC has one boot time on every
//     link (USB + radio of the same aircraft is fine); two FCs show two boot times — on two links, or as a
//     clock jumping back and forth on one link.
//  2. Two radio pairs on the same NETID: each ground radio hears both aircraft (both links carry the same
//     two SYSIDs) — the radios collide and drop packets.
//  3. Per link: which vehicles it carries and the SiK radio status (RSSI, errors) when the radio reports it.
class MLLinkWatch : public QObject
{
    Q_OBJECT
    // [{sysid, kind: "twoLinks"|"oneLink", links: "COM5, COM7", offsetSec}]
    Q_PROPERTY(QVariantList duplicates READ duplicates NOTIFY changed)
    // [{name, sysids: [1,2], rssi, remrssi, rxerrors, fixed, radioAge}]   radio fields only when RADIO_STATUS seen
    Q_PROPERTY(QVariantList links      READ links      NOTIFY changed)
    // links that carry the same ≥2 vehicles (radios on one NETID): "COM5, COM7" or ""
    Q_PROPERTY(QString      crosstalk  READ crosstalk  NOTIFY changed)

public:
    explicit MLLinkWatch(QObject *parent = nullptr);

    QVariantList duplicates() const { return _dupList; }
    QVariantList links() const { return _linkList; }
    QString crosstalk() const { return _crosstalk; }

    // Field fix for a duplicate ID, done by the operator with ONE aircraft connected (never automatic):
    // writes the vehicle ID parameter (PX4 MAV_SYS_ID / ArduPilot SYSID_THISMAV) of a disarmed vehicle.
    // The new ID takes effect after the FC restarts. Returns "" or the reason it was not done.
    Q_INVOKABLE QString setVehicleId(int vehicleId, int newId);
    // FC restart (disarmed only) so the new ID takes effect
    Q_INVOKABLE QString rebootVehicle(int vehicleId);
    Q_INVOKABLE QString idParamName(int vehicleId) const;

signals:
    void changed();
    // v1.3.15: the operator's command target went away; QGC moved the target to another vehicle
    void targetLost(int lostId, int newId);
    // v1.3.15: a vehicle other than the target went away; the operator's target was kept
    void targetKept(int removedId, int keptId);

private slots:
    void _message(LinkInterface *link, const mavlink_message_t &msg);
    void _evaluate();

private:
    void _vehicleRemoved(int id);
    int _chosen = 0;                    // the operator's command target (sysid)
    bool _removing = false;             // QGC is resetting the target after a removal: not the operator's choice

    struct Clock {                      // one (sysid, link): the FC boot clock as seen on that link
        qint64 lastBoot = -1;           // last time_boot_ms
        qint64 lastRx = 0;              // GCS ms
        QList<qint64> back;             // GCS ms of backward jumps of the boot clock
        QList<QPair<qint64, qint64>> epochs;  // (GCS ms, GCS ms − time_boot_ms) — boot moment estimates
    };
    struct LinkInfo {
        QString name;
        QHash<int, qint64> sysSeen;     // autopilot sysid → GCS ms of its last heartbeat on this link
        int rssi = -1, remrssi = -1, rxerrors = -1, fixed = -1;
        qint64 radioRx = 0;
    };
    QHash<quintptr, LinkInfo> _link;
    QHash<QPair<int, quintptr>, Clock> _clock;
    QHash<int, int> _dupHits;           // sysid → consecutive evaluations that found a conflict
    QElapsedTimer _t;
    QTimer _eval;
    QVariantList _dupList, _linkList;
    QString _crosstalk;
    QString _linkDesc;
};
