#pragma once

#include <QtCore/QElapsedTimer>
#include <QtCore/QHash>
#include <QtCore/QSet>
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
    // v1.3.16: links that carried a different vehicle in an earlier session: [{link, was, now}]
    Q_PROPERTY(QVariantList swaps      READ swaps      NOTIFY changed)

public:
    explicit MLLinkWatch(QObject *parent = nullptr);

    QVariantList duplicates() const { return _dupList; }
    QVariantList links() const { return _linkList; }
    QString crosstalk() const { return _crosstalk; }
    QVariantList swaps() const { return _swaps; }

    // Field fix for a duplicate ID, done by the operator with ONE aircraft connected (never automatic):
    // writes the vehicle ID parameter (PX4 MAV_SYS_ID / ArduPilot SYSID_THISMAV) of a disarmed vehicle.
    // The new ID takes effect after the FC restarts. Returns "" or the reason it was not done.
    Q_INVOKABLE QString setVehicleId(int vehicleId, int newId);
    // FC restart (disarmed only) so the new ID takes effect
    Q_INVOKABLE QString rebootVehicle(int vehicleId);
    Q_INVOKABLE QString idParamName(int vehicleId) const;
    // v1.3.16: the next ID to give a vehicle: not used by a connected vehicle, nor remembered for another link
    Q_INVOKABLE int suggestId(int currentId) const;
    // v1.3.16: safety parameters of every connected vehicle side by side (read-only):
    //   {vehicles: [{sysid, firmware, ready}], rows: [{name, label, values: ["…"], differs, note}], diffCount}
    Q_INVOKABLE QVariantMap paramTable() const;
    // v1.3.16: forget the "this link carried another vehicle last time" notices
    Q_INVOKABLE void clearSwaps();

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
        // v1.3.16: position (GLOBAL_POSITION_INT) — two FCs booted within 2 s of each other have similar boot
        // moments, but not the same position: on one link the position flips A→B→A, on two links they differ
        double lat[3] = {0, 0, 0}, lon[3] = {0, 0, 0};
        qint64 posRx[3] = {0, 0, 0};
        int nPos = 0;
        double speed = 0;               // m/s, horizontal (vx, vy)
        QList<qint64> flips;            // GCS ms of A→B→A position flips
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
    QVariantList _swaps;
    QSet<QString> _swapSeen;            // link names already checked against the remembered map this session
};
