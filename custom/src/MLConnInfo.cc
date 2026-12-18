#include "MLConnInfo.h"

#include "LinkInterface.h"
#include "LinkManager.h"
#include "MAVLinkProtocol.h"
#include "MLDemo.h"
#include "MultiVehicleManager.h"
#include "QmlObjectListModel.h"
#include "QGCLoggingCategory.h"
#include "UDPLink.h"
#include "Vehicle.h"
#include "VehicleLinkManager.h"
#ifndef QGC_NO_SERIAL_LINK
#include "QGCSerialPortInfo.h"
#include "SerialLink.h"
#endif

#include <QtCore/QCoreApplication>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QJsonDocument>
#include <QtNetwork/QHostAddress>
#include <QtNetwork/QNetworkInterface>

#include <algorithm>

#ifdef Q_OS_WIN
#include <windows.h>
#include <tlhelp32.h>
#endif

QGC_LOGGING_CATEGORY(MLConnInfoLog, "MobilityLab.ConnInfo")

MLConnInfo *MLConnInfo::_instance = nullptr;

namespace {
constexpr qint64 kFreshMs = 5000;           // data older than this is not "now"
constexpr qint64 kSilentLinkMs = 15000;     // an open link that received no MAVLink for this long
constexpr qint64 kFlapWindowMs = 120000;    // telemetry drops counted over 2 min
constexpr int kFlapDrops = 3;               // … this many = unstable
constexpr qint64 kUnstableRepeatMs = 300000;    // "unstable" announced at most every 5 min per vehicle
constexpr qint64 kScanMs = 10000;           // running-program scan

QList<Vehicle *> vehicleList()
{
    QList<Vehicle *> r;
    QmlObjectListModel *m = MultiVehicleManager::instance()->vehicles();
    for (int i = 0; m && i < m->count(); i++) {
        if (Vehicle *v = m->value<Vehicle *>(i)) {
            r << v;
        }
    }
    return r;
}

// SYS_STATUS sensor bits worth showing (control loops, geofence etc. left out; bit 28 = "not ready to arm")
struct Sensor { quint32 bit; const char *key; };
const Sensor kSensors[] = {
    {1u << 0, "gyro"}, {1u << 1, "accel"}, {1u << 2, "mag"}, {1u << 3, "baro"}, {1u << 5, "gps"},
    {1u << 6, "flow"}, {1u << 7, "vision"}, {1u << 8, "laser"}, {1u << 16, "rc"}, {1u << 15, "motors"},
    {1u << 17, "gyro2"}, {1u << 18, "accel2"}, {1u << 19, "mag2"}, {1u << 21, "ahrs"}, {1u << 24, "logging"},
    {1u << 25, "battery"}, {1u << 26, "proximity"}, {1u << 29, "avoidance"},
};

QString compKind(int compid, int type)
{
    switch (type) {         // MAV_TYPE values (numbers: older MAVLink headers lack some names)
    case 30: return QStringLiteral("camera");
    case 26: return QStringLiteral("gimbal");
    case 18: return QStringLiteral("computer");
    case 27: return QStringLiteral("adsb");
    case 34: return QStringLiteral("remoteid");
    case 36: return QStringLiteral("battery");
    case 37: return QStringLiteral("parachute");
    case 39: return QStringLiteral("osd");
    case 41: return QStringLiteral("gps");
    default: break;
    }
    if (compid >= 100 && compid <= 105) return QStringLiteral("camera");
    if (compid == 154 || (compid >= 171 && compid <= 175)) return QStringLiteral("gimbal");
    if (compid >= 191 && compid <= 194) return QStringLiteral("computer");
    if (compid == 68) return QStringLiteral("radio");
    return QStringLiteral("other");
}
}

MLConnInfo::MLConnInfo(QObject *parent)
    : QObject(parent)
{
    _instance = this;
    _t.start();
    _testWifiNet = qEnvironmentVariable("ML_TEST_WIFI_NET");
    connect(MAVLinkProtocol::instance(), &MAVLinkProtocol::messageReceived, this, &MLConnInfo::_message);
    auto *mvm = MultiVehicleManager::instance();
    connect(mvm, &MultiVehicleManager::vehicleAdded, this, &MLConnInfo::_watchVehicle);
    connect(mvm, &MultiVehicleManager::vehicleRemoved, this, [this](Vehicle *v) {
        if (v) {
            _watched.remove(v->id());
        }
        QTimer::singleShot(0, this, &MLConnInfo::_evaluate);
    });
    _timer.setInterval(1000);
    connect(&_timer, &QTimer::timeout, this, &MLConnInfo::_evaluate);
    _timer.start();
}

void MLConnInfo::_watchVehicle(Vehicle *v)
{
    if (!v || _watched.contains(v->id())) {
        return;
    }
    _watched.insert(v->id());
    const int id = v->id();
    connect(v->vehicleLinkManager(), &VehicleLinkManager::communicationLostChanged, this, [this, id](bool lost) {
        if (lost) {
            _veh[id].drops.append(_t.elapsed());
        }
    });
}

void MLConnInfo::_message(LinkInterface *link, const mavlink_message_t &msg)
{
    if (!link) {
        return;
    }
    const qint64 now = _t.elapsed();
    const quintptr lk = reinterpret_cast<quintptr>(link);
    Lk &l = _lk[lk];
    l.msgs++;
    l.lastMsg = now;
    if (msg.sysid == 0 || msg.sysid == 255) {
        return;
    }
    Veh &d = _veh[msg.sysid];
    d.linkRx[lk] = now;
    switch (msg.msgid) {
    case MAVLINK_MSG_ID_HEARTBEAT: {
        mavlink_heartbeat_t hb;
        mavlink_msg_heartbeat_decode(&msg, &hb);
        if (hb.type != MAV_TYPE_GCS) {
            d.comps[msg.compid] = Comp{hb.type, hb.autopilot, now};
        }
        break;
    }
    case MAVLINK_MSG_ID_SYS_STATUS: {
        if (msg.compid != MAV_COMP_ID_AUTOPILOT1) {
            break;
        }
        mavlink_sys_status_t s;
        mavlink_msg_sys_status_decode(&msg, &s);
        d.sys = true;
        d.present = s.onboard_control_sensors_present;
        d.enabled = s.onboard_control_sensors_enabled;
        d.health = s.onboard_control_sensors_health;
        d.mv = s.voltage_battery == UINT16_MAX ? -1 : s.voltage_battery;
        d.pct = s.battery_remaining;
        d.sysRx = now;
        break;
    }
    case MAVLINK_MSG_ID_GPS_RAW_INT: {
        mavlink_gps_raw_int_t g;
        mavlink_msg_gps_raw_int_decode(&msg, &g);
        d.fix = g.fix_type;
        d.sats = g.satellites_visible == 255 ? -1 : g.satellites_visible;
        d.gpsRx = now;
        break;
    }
    case MAVLINK_MSG_ID_RC_CHANNELS: {
        mavlink_rc_channels_t r;
        mavlink_msg_rc_channels_decode(&msg, &r);
        d.rcCount = r.chancount;
        d.rcRssi = r.rssi;
        d.rcRx = now;
        break;
    }
    case MAVLINK_MSG_ID_RADIO_STATUS: {
        mavlink_radio_status_t r;
        mavlink_msg_radio_status_decode(&msg, &r);
        d.radioRssi = r.rssi;
        d.radioRem = r.remrssi;
        d.radioRx = now;
        break;
    }
    default:
        break;
    }
}

void MLConnInfo::_watchLinks()
{
    const qint64 now = _t.elapsed();
    QSet<quintptr> alive;
    for (const SharedLinkInterfacePtr &sp : LinkManager::instance()->links()) {
        LinkInterface *link = sp.get();
        if (!link) {
            continue;
        }
        const quintptr k = reinterpret_cast<quintptr>(link);
        alive.insert(k);
        Lk &l = _lk[k];
        if (!l.link) {
            l.link = link;
            l.opened = now;
            l.name = link->linkConfiguration() ? link->linkConfiguration()->name() : QString();
            connect(link, &LinkInterface::bytesReceived, this, [this, k](LinkInterface *, const QByteArray &data) {
                auto it = _lk.find(k);
                if (it != _lk.end()) {
                    it->bytes += data.size();
                    it->lastBytes = _t.elapsed();
                }
            });
            connect(link, &LinkInterface::communicationError, this, [this, k](const QString &, const QString &error) {
                auto it = _lk.find(k);
                if (it != _lk.end()) {
                    it->error = error;
                    it->errorAt = _t.elapsed();
                    qCWarning(MLConnInfoLog).noquote() << "MLCONNERR" << it->name << error;
                }
            });
        }
    }
    for (auto it = _lk.begin(); it != _lk.end();) {
        if (!alive.contains(it.key()) || !it->link) {
            it = _lk.erase(it);
        } else {
            ++it;
        }
    }
}

QString MLConnInfo::_kindOfAddress(const QString &ip, QString *ifName) const
{
    const QHostAddress a(ip);
    if (!_testWifiNet.isEmpty() && a.isInSubnet(QHostAddress::parseSubnet(_testWifiNet))) {
        if (ifName) *ifName = QStringLiteral("Wi-Fi (test)");
        return QStringLiteral("wifi");
    }
    if (a.isLoopback()) {
        return QStringLiteral("local");
    }
    for (const QNetworkInterface &nif : QNetworkInterface::allInterfaces()) {
        if (!(nif.flags() & QNetworkInterface::IsUp) || !(nif.flags() & QNetworkInterface::IsRunning)) {
            continue;
        }
        for (const QNetworkAddressEntry &e : nif.addressEntries()) {
            if (e.ip().protocol() != QAbstractSocket::IPv4Protocol || !a.isInSubnet(e.ip(), e.prefixLength())) {
                continue;
            }
            if (ifName) *ifName = nif.humanReadableName();
            if (e.ip() == a || nif.type() == QNetworkInterface::Loopback) return QStringLiteral("local");
            if (nif.type() == QNetworkInterface::Wifi || nif.type() == QNetworkInterface::Ieee80211) return QStringLiteral("wifi");
            if (nif.type() == QNetworkInterface::Ethernet) return QStringLiteral("ethernet");
            return QStringLiteral("network");
        }
    }
    return QStringLiteral("network");
}

QString MLConnInfo::_kindOfLink(LinkInterface *link, QString *detail, QStringList *senders) const
{
    if (MLDemo::isDemoLink(link)) {
        return QStringLiteral("demo");
    }
    if (auto *u = qobject_cast<UDPLink *>(link)) {
        if (senders) *senders = u->senderAddresses();
        if (detail) *detail = QStringLiteral("UDP %1").arg(u->localPort());
        return QStringLiteral("udp");
    }
#ifndef QGC_NO_SERIAL_LINK
    if (qobject_cast<SerialLink *>(link)) {
        const auto *sc = qobject_cast<const SerialConfiguration *>(link->linkConfiguration().get());
        const QString port = sc ? sc->portName().trimmed() : QString();
        if (detail) *detail = sc ? QStringLiteral("%1 · %2").arg(QFileInfo(port).fileName().isEmpty() ? port : QFileInfo(port).fileName()).arg(sc->baud()) : QString();
        for (const QGCSerialPortInfo &p : QGCSerialPortInfo::availablePorts()) {
            if (p.systemLocation().trimmed() != port && p.portName().trimmed() != port) {
                continue;
            }
            QGCSerialPortInfo::BoardType_t type = QGCSerialPortInfo::BoardTypeUnknown;
            QString board;
            if (p.getBoardInfo(type, board)) {
                if (type == QGCSerialPortInfo::BoardTypePixhawk || type == QGCSerialPortInfo::BoardTypeOpenPilot) return QStringLiteral("usb");
                if (type == QGCSerialPortInfo::BoardTypeSiKRadio) return QStringLiteral("radio");
            }
        }
        return QStringLiteral("serial");
    }
#endif
    if (link->linkConfiguration() && link->linkConfiguration()->type() == LinkConfiguration::TypeTcp) {
        return QStringLiteral("tcp");
    }
    return QStringLiteral("other");
}

QStringList MLConnInfo::_scanPrograms() const
{
    // other ground-control programs: a UDP port shared with ShareAddress splits the vehicles' datagrams between
    // programs, a serial port opens in one program only
    static const QList<QPair<QString, QString>> known = {
        {QStringLiteral("qgroundcontrol"), QStringLiteral("QGroundControl")},
        {QStringLiteral("missionplanner"), QStringLiteral("Mission Planner")},
        {QStringLiteral("apmplanner2"), QStringLiteral("APM Planner")},
        {QStringLiteral("mavproxy"), QStringLiteral("MAVProxy")},
        {QStringLiteral("mobilitylabgcs"), QStringLiteral("MobilityLab GCS")},
    };
    const qint64 self = QCoreApplication::applicationPid();
    QStringList names;
    auto match = [&](QString exe, qint64 pid) {
        exe = exe.toLower();
        if (exe.endsWith(QLatin1String(".exe"))) exe.chop(4);
        for (const auto &k : known) {
            if (exe == k.first && pid != self && !names.contains(k.second)) {
                names << k.second;
            }
        }
    };
#ifdef Q_OS_WIN
    HANDLE snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snap != INVALID_HANDLE_VALUE) {
        PROCESSENTRY32W pe;
        pe.dwSize = sizeof(pe);
        if (Process32FirstW(snap, &pe)) {
            do {
                match(QString::fromWCharArray(pe.szExeFile), static_cast<qint64>(pe.th32ProcessID));
            } while (Process32NextW(snap, &pe));
        }
        CloseHandle(snap);
    }
#elif defined(Q_OS_LINUX)
    const QStringList pids = QDir(QStringLiteral("/proc")).entryList(QDir::Dirs | QDir::NoDotAndDotDot);
    for (const QString &p : pids) {
        bool ok = false;
        const qint64 pid = p.toLongLong(&ok);
        if (!ok) continue;
        QFile f(QStringLiteral("/proc/%1/comm").arg(p));
        if (f.open(QIODevice::ReadOnly)) {
            match(QString::fromLocal8Bit(f.readAll()).trimmed(), pid);
        }
    }
#endif
    return names;
}

QString MLConnInfo::routeKind(int sysid) const
{
    for (const QVariant &v : _vehicles) {
        const QVariantMap m = v.toMap();
        if (m.value(QStringLiteral("sysid")).toInt() == sysid) {
            const QVariantList r = m.value(QStringLiteral("routes")).toList();
            return r.isEmpty() ? QString() : r.first().toMap().value(QStringLiteral("kind")).toString();
        }
    }
    return QString();
}

QVariantMap MLConnInfo::vehicle(int sysid) const
{
    for (const QVariant &v : _vehicles) {
        if (v.toMap().value(QStringLiteral("sysid")).toInt() == sysid) {
            return v.toMap();
        }
    }
    return QVariantMap();
}

void MLConnInfo::_evaluate()
{
    _watchLinks();
    const qint64 now = _t.elapsed();
    const QList<Vehicle *> vs = vehicleList();
    for (Vehicle *v : vs) {
        _watchVehicle(v);
    }

    // ---- this PC's networks
    QVariantList net;
    bool wifiUp = false;
    QStringList wifiIps;
    for (const QNetworkInterface &nif : QNetworkInterface::allInterfaces()) {
        if (!(nif.flags() & QNetworkInterface::IsUp) || !(nif.flags() & QNetworkInterface::IsRunning) || nif.type() == QNetworkInterface::Loopback) {
            continue;
        }
        QStringList ips;
        for (const QNetworkAddressEntry &e : nif.addressEntries()) {
            if (e.ip().protocol() == QAbstractSocket::IPv4Protocol) ips << e.ip().toString();
        }
        if (ips.isEmpty()) continue;
        const bool wifi = nif.type() == QNetworkInterface::Wifi || nif.type() == QNetworkInterface::Ieee80211;
        const QString kind = wifi ? QStringLiteral("wifi") : nif.type() == QNetworkInterface::Ethernet ? QStringLiteral("ethernet") : QStringLiteral("other");
        if (wifi) { wifiUp = true; wifiIps << ips; }
        net.append(QVariantMap{{QStringLiteral("name"), nif.humanReadableName()}, {QStringLiteral("kind"), kind}, {QStringLiteral("ips"), ips.join(QStringLiteral(", "))}});
    }

    // ---- links
    QSet<int> vehicleIds;                // sender lists show vehicles only (not forwarded GCS / companion IDs)
    for (Vehicle *v : vs) vehicleIds.insert(v->id());
    QVariantList linkList;
    QHash<quintptr, QPair<QString, QString>> kindOf;     // link → (kind, detail)
    QHash<quintptr, QStringList> sendersOf;
    for (auto it = _lk.constBegin(); it != _lk.constEnd(); ++it) {
        if (!it->link) continue;
        QString detail;
        QStringList senders;
        const QString kind = _kindOfLink(it->link, &detail, &senders);
        kindOf[it.key()] = {kind, detail};
        sendersOf[it.key()] = senders;
        QVariantList sl;
        for (const QString &s : senders) {
            const QStringList p = s.split(QLatin1Char(' '));
            QString ifn;
            const QString addr = p.value(0);
            QVariantList ids;
            for (const QString &x : p.value(1).split(QLatin1Char(','), Qt::SkipEmptyParts)) {
                if (vehicleIds.contains(x.toInt())) ids << x.toInt();
            }
            sl.append(QVariantMap{{QStringLiteral("addr"), addr}, {QStringLiteral("sysids"), ids},
                                  {QStringLiteral("kind"), _kindOfAddress(addr.section(QLatin1Char(':'), 0, 0), &ifn)}, {QStringLiteral("iface"), ifn}});
        }
        linkList.append(QVariantMap{
            {QStringLiteral("name"), it->name}, {QStringLiteral("kind"), kind}, {QStringLiteral("detail"), detail},
            {QStringLiteral("senders"), sl}, {QStringLiteral("bytes"), it->bytes}, {QStringLiteral("msgs"), it->msgs},
            {QStringLiteral("msgAge"), it->lastMsg > 0 ? now - it->lastMsg : -1},
            {QStringLiteral("error"), (it->errorAt > 0 && now - it->errorAt < 60000) ? it->error : QString()},
        });
    }

    // ---- vehicles
    QVariantList vehicles;
    for (Vehicle *v : vs) {
        const int id = v->id();
        Veh &d = _veh[id];
        QVariantList routes;
        QList<QPair<qint64, QVariantMap>> rs;
        for (auto it = d.linkRx.constBegin(); it != d.linkRx.constEnd(); ++it) {
            if (!kindOf.contains(it.key())) continue;
            QString kind = kindOf[it.key()].first, detail = kindOf[it.key()].second, addr, iface;
            if (kind == QLatin1String("udp")) {
                // the sender that carried this vehicle ID (one sender can carry several vehicles: a Wi-Fi bridge)
                const QStringList &snd = sendersOf[it.key()];
                for (const QString &s : snd) {
                    const QStringList p = s.split(QLatin1Char(' '));
                    if (p.value(1).split(QLatin1Char(',')).contains(QString::number(id))) { addr = p.value(0); break; }
                }
                if (addr.isEmpty() && snd.size() == 1) {
                    addr = snd.first().section(QLatin1Char(' '), 0, 0);     // only one sender on this link
                }
                kind = addr.isEmpty() ? QStringLiteral("network") : _kindOfAddress(addr.section(QLatin1Char(':'), 0, 0), &iface);
            }
            rs.append({it.value(), QVariantMap{{QStringLiteral("kind"), kind}, {QStringLiteral("link"), _lk.value(it.key()).name},
                                               {QStringLiteral("detail"), detail}, {QStringLiteral("addr"), addr}, {QStringLiteral("iface"), iface},
                                               {QStringLiteral("age"), now - it.value()}}});
        }
        std::sort(rs.begin(), rs.end(), [](const auto &a, const auto &b) { return a.first > b.first; });
        for (const auto &r : rs) routes.append(r.second);

        // equipment the FC reports
        QVariantList eq;
        const bool sysFresh = d.sys && now - d.sysRx < kFreshMs;
        if (sysFresh) {
            for (const Sensor &s : kSensors) {
                if (!(d.present & s.bit)) continue;
                const QString st = !(d.enabled & s.bit) ? QStringLiteral("off") : (d.health & s.bit) ? QStringLiteral("ok") : QStringLiteral("bad");
                QString detail;
                const QString key = QString::fromLatin1(s.key);
                if (key == QLatin1String("gps") && now - d.gpsRx < kFreshMs) {
                    static const char *fixes[] = {"0", "0", "2D", "3D", "DGPS", "RTK Float", "RTK Fixed", "Static", "PPP"};
                    detail = d.fix >= 2 && d.fix <= 8 ? QString::fromLatin1(fixes[d.fix]) : tr("위치 고정 안 됨");
                    if (d.sats >= 0) detail += tr(" · 위성 %1개").arg(d.sats);
                } else if (key == QLatin1String("rc") && now - d.rcRx < kFreshMs) {
                    detail = tr("%1채널").arg(d.rcCount);
                    if (d.rcRssi >= 0 && d.rcRssi < 255) detail += tr(" · 수신 %1%").arg(qRound(d.rcRssi * 100.0 / 254.0));
                } else if (key == QLatin1String("battery") && d.mv > 0) {
                    detail = QStringLiteral("%1 V").arg(d.mv / 1000.0, 0, 'f', 1) + (d.pct >= 0 ? QStringLiteral(" · %1%").arg(d.pct) : QString());
                }
                eq.append(QVariantMap{{QStringLiteral("key"), key}, {QStringLiteral("state"), st}, {QStringLiteral("detail"), detail}});
            }
            if (!(d.present & (1u << 25)) && d.mv > 0) {
                eq.append(QVariantMap{{QStringLiteral("key"), QStringLiteral("battery")}, {QStringLiteral("state"), QStringLiteral("ok")},
                                      {QStringLiteral("detail"), QStringLiteral("%1 V").arg(d.mv / 1000.0, 0, 'f', 1) + (d.pct >= 0 ? QStringLiteral(" · %1%").arg(d.pct) : QString())}});
            }
        }
        if (d.radioRx > 0) {
            const bool fresh = now - d.radioRx < kFreshMs;
            eq.append(QVariantMap{{QStringLiteral("key"), QStringLiteral("radio")}, {QStringLiteral("state"), fresh ? QStringLiteral("ok") : QStringLiteral("nodata")},
                                  {QStringLiteral("detail"), fresh ? tr("신호 %1 · 상대 %2").arg(d.radioRssi).arg(d.radioRem) : QString()}});
        }
        // other MAVLink devices on this vehicle ID
        QVariantList comps;
        for (auto it = d.comps.constBegin(); it != d.comps.constEnd(); ++it) {
            if (it.key() == MAV_COMP_ID_AUTOPILOT1) continue;
            comps.append(QVariantMap{{QStringLiteral("compid"), it.key()}, {QStringLiteral("kind"), compKind(it.key(), it->type)},
                                     {QStringLiteral("age"), now - it->rx}, {QStringLiteral("fresh"), now - it->rx < kFreshMs}});
        }
        QString fw = v->firmwareTypeString();
        if (v->firmwareMajorVersion() >= 0) {
            fw += QStringLiteral(" %1.%2.%3").arg(v->firmwareMajorVersion()).arg(qMax(0, v->firmwareMinorVersion())).arg(qMax(0, v->firmwarePatchVersion()));
        }
        while (!d.drops.isEmpty() && now - d.drops.first() > kFlapWindowMs) d.drops.removeFirst();
        vehicles.append(QVariantMap{
            {QStringLiteral("sysid"), id}, {QStringLiteral("firmware"), fw}, {QStringLiteral("type"), v->vehicleTypeString()},
            {QStringLiteral("routes"), routes}, {QStringLiteral("equipment"), eq}, {QStringLiteral("sysData"), sysFresh},
            {QStringLiteral("components"), comps}, {QStringLiteral("lost"), v->vehicleLinkManager()->communicationLost()},
            {QStringLiteral("loss"), qRound(v->mavlinkLossPercent())}, {QStringLiteral("received"), static_cast<qlonglong>(v->mavlinkReceivedCount())},
            {QStringLiteral("drops"), d.drops.size()},
        });
        const QString route = routes.isEmpty() ? QStringLiteral("-") : routes.first().toMap().value(QStringLiteral("kind")).toString() + QLatin1Char(' ')
                                + routes.first().toMap().value(QStringLiteral("addr")).toString();
        static QHash<int, QString> lastRoute;
        if (lastRoute.value(id) != route && !routes.isEmpty()) {
            lastRoute[id] = route;
            qCWarning(MLConnInfoLog).noquote() << "MLCONN vehicle" << id << "route" << route.trimmed() << "via" << routes.first().toMap().value(QStringLiteral("link")).toString();
        }
    }

    // ---- problems
    QVariantList probs;
    auto add = [&](const QString &key, int level, const QString &title, const QString &detail, const QString &fix) {
        probs.append(QVariantMap{{QStringLiteral("key"), key}, {QStringLiteral("level"), level}, {QStringLiteral("title"), title},
                                 {QStringLiteral("detail"), detail}, {QStringLiteral("fix"), fix}});
    };
    if (now - _othersAt > kScanMs) {
        _othersAt = now;
        _others = _scanPrograms();
        const QString joined = _others.join(QStringLiteral(", "));
        if (joined != _othersSaid) {
            _othersSaid = joined;
            if (!joined.isEmpty()) {
                qCWarning(MLConnInfoLog).noquote() << "MLCONNPROG" << joined;
                emit otherGcs(joined);
            }
        }
    }
    if (!_others.isEmpty()) {
        add(QStringLiteral("otherGcs"), vs.isEmpty() ? 3 : 2, tr("다른 관제 프로그램이 실행 중: %1").arg(_others.join(QStringLiteral(", "))),
            tr("와이파이(UDP 14550)와 시리얼 포트는 한 프로그램만 제대로 받을 수 있습니다. 같이 켜 두면 기체 신호가 나뉘거나 일부 기체만 잡힙니다."),
            tr("그 프로그램을 완전히 닫으세요(작업 관리자에서도 확인)."));
    }
    bool anyUdpData = false;
    for (auto it = _lk.constBegin(); it != _lk.constEnd(); ++it) {
        if (it->link && kindOf.value(it.key()).first == QLatin1String("udp") && it->msgs > 0) anyUdpData = true;
    }
    for (auto it = _lk.constBegin(); it != _lk.constEnd(); ++it) {
        if (!it->link) continue;
        const QString kind = kindOf.value(it.key()).first;
        if (it->errorAt > 0 && now - it->errorAt < 60000) {
            const QString e = it->error.toLower();
            QString why = it->error;
            if (e.contains(QLatin1String("access")) || e.contains(QLatin1String("permission")) || e.contains(QLatin1String("busy")) || e.contains(QLatin1String("in use"))) {
                why = tr("포트를 열 수 없습니다 — 다른 프로그램이 쓰는 중이거나 권한이 없습니다 (%1)").arg(it->error);
            } else if (e.contains(QLatin1String("no such")) || e.contains(QLatin1String("not found")) || e.contains(QLatin1String("removed"))) {
                why = tr("장치가 사라졌습니다 — 케이블·USB 연결을 확인하세요 (%1)").arg(it->error);
            } else if (e.contains(QLatin1String("bind"))) {
                why = tr("수신 포트를 열지 못했습니다 — 다른 프로그램이 같은 포트를 쓰는 중일 수 있습니다 (%1)").arg(it->error);
            }
            add(QStringLiteral("err:") + it->name, 2, tr("%1 연결 오류").arg(it->name), why, QString());
        }
        const bool silent = it->msgs == 0 && now - it->opened > kSilentLinkMs;
        if (kind == QLatin1String("udp")) {
            if (silent && vs.isEmpty() && !anyUdpData) {
                const QString pcWifi = wifiUp ? tr("이 PC 와이파이: %1").arg(wifiIps.join(QStringLiteral(", ")))
                                              : tr("이 PC는 와이파이에 연결되어 있지 않습니다");
                if (it->bytes > 0) {
                    add(QStringLiteral("udpJunk"), 2, tr("%1: 데이터는 들어오지만 기체 신호(MAVLink)가 아닙니다").arg(kindOf.value(it.key()).second),
                        pcWifi, tr("와이파이 모듈의 프로토콜 설정이 MAVLink인지 확인하세요."));
                } else {
                    add(QStringLiteral("udpNoData"), 2, tr("와이파이·네트워크(%1)로 들어오는 기체 신호가 없습니다").arg(kindOf.value(it.key()).second), pcWifi,
                        tr("① PC가 기체(모뎀) 와이파이에 연결됐는지  ② Windows 방화벽에서 MobilityLabGCS 허용(개인·공용 모두)  ③ 와이파이 모듈이 이 PC 주소(또는 브로드캐스트)와 포트 14550으로 보내는지  ④ 다른 관제 프로그램이 꺼져 있는지"));
                }
            }
        } else if (kind == QLatin1String("usb") || kind == QLatin1String("radio") || kind == QLatin1String("serial")) {
            if (silent) {
                if (it->bytes > 0) {
                    add(QStringLiteral("serJunk:") + it->name, 2, tr("%1: 데이터는 들어오지만 기체 신호(MAVLink)가 아닙니다").arg(kindOf.value(it.key()).second),
                        tr("속도(보드레이트)가 맞지 않을 가능성이 큽니다."), tr("USB 직결은 115200, 무선 모뎀은 보통 57600 — 연결 도우미에서 다른 속도로 다시 연결하세요."));
                } else {
                    add(QStringLiteral("serNoData:") + it->name, 2, tr("%1: 포트는 열렸지만 아무 데이터도 없습니다").arg(kindOf.value(it.key()).second),
                        kind == QLatin1String("radio") ? tr("기체 쪽 모뎀이 꺼졌거나 모뎀 짝(NETID·주파수)이 맞지 않습니다.") : tr("기체 전원과 케이블을 확인하세요."),
                        kind == QLatin1String("radio") ? tr("기체 전원, 두 모뎀의 연결 LED(고정 점등), 같은 NETID인지 확인하세요.") : QString());
                }
            }
        }
    }
    for (const QVariant &vv : vehicles) {
        const QVariantMap m = vv.toMap();
        const int id = m.value(QStringLiteral("sysid")).toInt();
        const int drops = m.value(QStringLiteral("drops")).toInt();
        if (drops >= kFlapDrops) {
            add(QStringLiteral("flap:%1").arg(id), 2, tr("%1번 기체 통신이 최근 2분 동안 %2번 끊겼다 붙었습니다").arg(id).arg(drops),
                tr("신호가 약하거나 간섭이 있습니다. \"통신 두절·복구\" 음성이 반복되는 원인입니다."),
                tr("거리·안테나 방향, 와이파이 채널 혼잡, 모뎀 전원을 확인하세요."));
            Veh &d = _veh[id];
            if (now - d.lastUnstable > kUnstableRepeatMs) {
                d.lastUnstable = now;
                qCWarning(MLConnInfoLog).noquote() << "MLCONNUNSTABLE" << id << drops;
                emit unstable(id, drops);
            }
        }
        const int loss = m.value(QStringLiteral("loss")).toInt();
        if (loss >= 15 && m.value(QStringLiteral("received")).toLongLong() > 3000) {
            add(QStringLiteral("loss:%1").arg(id), 1, tr("%1번 기체 통신 손실 %2%").arg(id).arg(loss),
                tr("받지 못한 메시지가 많습니다. 거리·간섭이 늘면 통신 두절로 이어질 수 있습니다."), QString());
        }
    }
    QStringList keys;
    for (const QVariant &p : probs) keys << p.toMap().value(QStringLiteral("key")).toString();
    const QString k = keys.join(QLatin1Char(','));
    if (k != _lastProblemKeys) {
        _lastProblemKeys = k;
        qCWarning(MLConnInfoLog).noquote() << "MLCONNPROB" << (k.isEmpty() ? QStringLiteral("none") : k);
    }

    _network = net;
    _linkList = linkList;
    _vehicles = vehicles;
    _problems = probs;
    emit changed();
}
