#pragma once

#include <QtCore/QElapsedTimer>
#include <QtCore/QHash>
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QSet>
#include <QtCore/QTimer>
#include <QtCore/QVariantList>

#include "MAVLinkLib.h"

class LinkInterface;
class Vehicle;

// v1.3.17: what is connected, how, and why something does not connect. Read-only: watches MAVLink traffic and
// the PC (network interfaces, running programs); never sends anything to a vehicle.
//
//  vehicles  per vehicle: the route(s) its data arrives on (Wi-Fi / wired network / USB to the FC / telemetry
//            radio / this PC), the flight stack, and the equipment the FC itself reports (SYS_STATUS sensor bits,
//            GPS fix, receiver, battery) plus other MAVLink devices on the same vehicle ID (camera, gimbal,
//            onboard computer, …). Nothing reported = "no data", never "OK".
//  problems  why a vehicle may not connect or keeps dropping: another ground-control program running (one UDP
//            port / serial port serves one program), a link that receives nothing or receives non-MAVLink bytes
//            (wrong baud rate), link errors (port in use, cable pulled), telemetry dropping again and again, high
//            packet loss.
//  network   this PC's network interfaces (Wi-Fi / wired) with their IPv4 addresses.
class MLConnInfo : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QVariantList vehicles READ vehicles NOTIFY changed)
    Q_PROPERTY(QVariantList problems READ problems NOTIFY changed)
    Q_PROPERTY(QVariantList network  READ network  NOTIFY changed)
    Q_PROPERTY(QVariantList links    READ links    NOTIFY changed)

public:
    explicit MLConnInfo(QObject *parent = nullptr);
    static MLConnInfo *instance() { return _instance; }

    QVariantList vehicles() const { return _vehicles; }
    QVariantList problems() const { return _problems; }
    QVariantList network() const { return _network; }
    QVariantList links() const { return _linkList; }

    // "wifi" | "ethernet" | "network" | "usb" | "radio" | "serial" | "tcp" | "local" | "demo" | "" — how the
    // vehicle's data arrives (its first route), for the connect announcement
    QString routeKind(int sysid) const;
    Q_INVOKABLE QVariantMap vehicle(int sysid) const;
    Q_INVOKABLE void refresh() { _evaluate(); }

signals:
    void changed();
    // telemetry of a vehicle dropped and came back again and again (count in the last 2 min)
    void unstable(int sysid, int drops);
    // another ground-control program was found running (names joined)
    void otherGcs(const QString &names);

private slots:
    void _message(LinkInterface *link, const mavlink_message_t &msg);
    void _evaluate();

private:
    struct Comp { int type = 0; int autopilot = 0; qint64 rx = 0; };
    struct Veh {
        QHash<quintptr, qint64> linkRx;     // link → GCS ms of its last message from this vehicle
        QHash<int, Comp> comps;             // compid → last heartbeat
        bool sys = false; quint32 present = 0, enabled = 0, health = 0; int mv = -1, pct = -1; qint64 sysRx = 0;
        int fix = -1, sats = -1; qint64 gpsRx = 0;
        int rcCount = -1, rcRssi = -1; qint64 rcRx = 0;
        int radioRssi = -1, radioRem = -1; qint64 radioRx = 0;
        QList<qint64> drops;                // GCS ms of telemetry losses
        qint64 lastUnstable = -1000000;
    };
    struct Lk {
        QPointer<LinkInterface> link;
        QString name;
        qint64 opened = 0;                  // GCS ms when first seen
        qint64 bytes = 0, msgs = 0;
        qint64 lastBytes = 0, lastMsg = 0;
        QString error; qint64 errorAt = 0;
    };
    QString _kindOfLink(LinkInterface *link, QString *detail, QStringList *senders) const;
    QString _kindOfAddress(const QString &ip, QString *ifName) const;
    void _watchLinks();
    void _watchVehicle(Vehicle *v);
    QStringList _scanPrograms() const;

    static MLConnInfo *_instance;
    QElapsedTimer _t;
    QTimer _timer;
    QHash<int, Veh> _veh;
    QHash<quintptr, Lk> _lk;
    QSet<int> _watched;
    QVariantList _vehicles, _problems, _network, _linkList;
    QStringList _others;
    qint64 _othersAt = -100000;
    QString _othersSaid;
    QString _testWifiNet;                   // ML_TEST_WIFI_NET (CI): senders in this subnet count as Wi-Fi
    QString _lastProblemKeys;
};
