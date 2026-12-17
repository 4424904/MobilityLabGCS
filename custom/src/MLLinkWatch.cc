#include "MLLinkWatch.h"

#include "LinkInterface.h"
#include "MAVLinkProtocol.h"
#include "MultiVehicleManager.h"
#include "QmlObjectListModel.h"
#include "ParameterManager.h"
#include "Fact.h"
#include "Vehicle.h"
#include "QGCLoggingCategory.h"

#include <QtCore/QSettings>

#include <algorithm>
#include <cmath>

QGC_LOGGING_CATEGORY(MLLinkWatchLog, "MobilityLab.LinkWatch")

namespace {
constexpr qint64 kEpochWindowMs = 6000;     // boot-moment estimate: min over the last 6 s (radio latency jitter)
constexpr qint64 kEpochSplitMs = 2000;      // two FCs: boot moments further apart than this
constexpr qint64 kBackJumpMs = 300;         // boot clock went back by more than this: another FC (or a reboot)
constexpr int kBackJumpsOneLink = 4;        // … this often in 15 s on one link: two FCs interleaved
constexpr int kHitsToReport = 3;            // consecutive 2 s evaluations before reporting (no flicker)

QList<Vehicle *> allVehicles()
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

double geoDist(double la1, double lo1, double la2, double lo2)
{
    const double k = 0.017453292519943295, dy = (la2 - la1) * 111320.0, dx = (lo2 - lo1) * 111320.0 * std::cos(la1 * k);
    return std::hypot(dx, dy);
}
}

MLLinkWatch::MLLinkWatch(QObject *parent)
    : QObject(parent)
{
    _t.start();
    connect(MAVLinkProtocol::instance(), &MAVLinkProtocol::messageReceived, this, &MLLinkWatch::_message);
    // v1.3.15: when ANY vehicle is removed, QGC resets the command target to the first vehicle in the list.
    // One aircraft's link going away must not move the operator's target to another aircraft.
    auto *mvm = MultiVehicleManager::instance();
    connect(mvm, &MultiVehicleManager::activeVehicleChanged, this, [this](Vehicle *v) {
        qCWarning(MLLinkWatchLog).noquote() << "MLTARGET" << (v ? v->id() : 0) << (_removing ? "(QGC after a removal)" : "");
        if (!_removing) {
            _chosen = v ? v->id() : 0;
        }
    });
    connect(mvm, &MultiVehicleManager::vehicleRemoved, this, [this](Vehicle *v) {
        if (v) {
            _vehicleRemoved(v->id());
        }
    });
    _eval.setInterval(2000);
    connect(&_eval, &QTimer::timeout, this, &MLLinkWatch::_evaluate);
    _eval.start();
}

void MLLinkWatch::_message(LinkInterface *link, const mavlink_message_t &msg)
{
    if (!link) {
        return;
    }
    const quintptr lk = reinterpret_cast<quintptr>(link);
    const qint64 now = _t.elapsed();
    LinkInfo &li = _link[lk];
    if (li.name.isEmpty() && link->linkConfiguration()) {
        li.name = link->linkConfiguration()->name();
    }
    switch (msg.msgid) {
    case MAVLINK_MSG_ID_HEARTBEAT: {
        mavlink_heartbeat_t hb;
        mavlink_msg_heartbeat_decode(&msg, &hb);
        // flight controllers only: not GCSs, radios, cameras or companion computers
        if (hb.autopilot != MAV_AUTOPILOT_INVALID && msg.compid == MAV_COMP_ID_AUTOPILOT1 && hb.type != MAV_TYPE_GCS) {
            li.sysSeen[msg.sysid] = now;
        }
        break;
    }
    case MAVLINK_MSG_ID_ATTITUDE: {
        if (msg.compid != MAV_COMP_ID_AUTOPILOT1) {
            break;
        }
        const qint64 boot = mavlink_msg_attitude_get_time_boot_ms(&msg);
        Clock &c = _clock[qMakePair(int(msg.sysid), lk)];
        if (c.lastBoot >= 0 && boot + kBackJumpMs < c.lastBoot) {
            c.back << now;
        }
        c.lastBoot = boot;
        c.lastRx = now;
        c.epochs << qMakePair(now, now - boot);
        while (!c.epochs.isEmpty() && now - c.epochs.first().first > kEpochWindowMs) {
            c.epochs.removeFirst();
        }
        break;
    }
    case MAVLINK_MSG_ID_GLOBAL_POSITION_INT: {
        if (msg.compid != MAV_COMP_ID_AUTOPILOT1) {
            break;
        }
        mavlink_global_position_int_t gp;
        mavlink_msg_global_position_int_decode(&msg, &gp);
        if (gp.lat == 0 && gp.lon == 0) {
            break;      // no position estimate
        }
        Clock &c = _clock[qMakePair(int(msg.sysid), lk)];
        for (int k = 2; k > 0; k--) {
            c.lat[k] = c.lat[k - 1]; c.lon[k] = c.lon[k - 1]; c.posRx[k] = c.posRx[k - 1];
        }
        c.lat[0] = gp.lat * 1e-7; c.lon[0] = gp.lon * 1e-7; c.posRx[0] = now;
        c.nPos = std::min(3, c.nPos + 1);
        c.speed = std::hypot(gp.vx, gp.vy) / 100.0;
        c.lastRx = std::max(c.lastRx, now);
        if (c.nPos == 3 && now - c.posRx[2] < 3000) {
            const double ab = geoDist(c.lat[0], c.lon[0], c.lat[1], c.lon[1]);
            const double aa = geoDist(c.lat[0], c.lon[0], c.lat[2], c.lon[2]);
            if (ab > 4.0 + c.speed && aa < 1.5) {
                c.flips << now;     // A → B → A: two positions interleaved
            }
        }
        while (!c.flips.isEmpty() && now - c.flips.first() > 10000) {
            c.flips.removeFirst();
        }
        break;
    }
    case MAVLINK_MSG_ID_RADIO_STATUS: {
        mavlink_radio_status_t rs;
        mavlink_msg_radio_status_decode(&msg, &rs);
        li.rssi = rs.rssi;
        li.remrssi = rs.remrssi;
        li.rxerrors = rs.rxerrors;
        li.fixed = rs.fixed;
        li.radioRx = now;
        break;
    }
    default:
        break;
    }
}

void MLLinkWatch::_evaluate()
{
    const qint64 now = _t.elapsed();
    // forget links that are gone (no traffic for 20 s) and old observations
    for (auto it = _link.begin(); it != _link.end();) {
        for (auto s = it->sysSeen.begin(); s != it->sysSeen.end();) {
            s = now - s.value() > 8000 ? it->sysSeen.erase(s) : std::next(s);
        }
        const bool idle = it->sysSeen.isEmpty() && now - it->radioRx > 6000;   // a closed link drops out of the list
        it = idle ? _link.erase(it) : std::next(it);
    }
    for (auto it = _clock.begin(); it != _clock.end();) {
        while (!it->back.isEmpty() && now - it->back.first() > 15000) {
            it->back.removeFirst();
        }
        it = now - it->lastRx > 20000 ? _clock.erase(it) : std::next(it);
    }

    // 1. same SYSID from two FCs
    QHash<int, QVariantMap> found;
    QHash<int, QList<quintptr>> bySys;
    for (auto it = _clock.cbegin(); it != _clock.cend(); ++it) {
        if (now - it->lastRx < 3000 && !it->epochs.isEmpty()) {
            bySys[it.key().first] << it.key().second;
        }
    }
    for (auto it = bySys.cbegin(); it != bySys.cend(); ++it) {
        const int sysid = it.key();
        auto epoch = [&](quintptr lk) {
            const Clock &c = _clock[qMakePair(sysid, lk)];
            qint64 m = c.epochs.first().second;
            for (const auto &e : c.epochs) {
                m = std::min(m, e.second);
            }
            return m;
        };
        // a) one link, the boot clock jumping back and forth: two FCs behind the same link
        for (quintptr lk : it.value()) {
            if (_clock[qMakePair(sysid, lk)].back.size() >= kBackJumpsOneLink) {
                found[sysid] = QVariantMap{{QStringLiteral("sysid"), sysid}, {QStringLiteral("kind"), QStringLiteral("oneLink")},
                                           {QStringLiteral("by"), QStringLiteral("boot")}, {QStringLiteral("links"), _link.value(lk).name},
                                           {QStringLiteral("offsetSec"), 0}};
            }
        }
        // b) two links, two different boot moments: a different FC on each link
        const QList<quintptr> lks = it.value();
        for (int i = 0; i < lks.size() && !found.contains(sysid); i++) {
            for (int j = i + 1; j < lks.size(); j++) {
                const qint64 d = std::llabs(epoch(lks[i]) - epoch(lks[j]));
                if (d > kEpochSplitMs) {
                    found[sysid] = QVariantMap{{QStringLiteral("sysid"), sysid}, {QStringLiteral("kind"), QStringLiteral("twoLinks")},
                                               {QStringLiteral("by"), QStringLiteral("boot")},
                                               {QStringLiteral("links"), QStringLiteral("%1, %2").arg(_link.value(lks[i]).name, _link.value(lks[j]).name)},
                                               {QStringLiteral("offsetSec"), double(d) / 1000.0}};
                    break;
                }
            }
        }
    }
    // c) v1.3.16 position: A→B→A flips on one link, or two links far apart (FCs booted within 2 s of each other)
    for (auto it = bySys.cbegin(); it != bySys.cend(); ++it) {
        const int sysid = it.key();
        if (found.contains(sysid)) {
            continue;
        }
        const QList<quintptr> lks = it.value();
        for (quintptr lk : lks) {
            if (_clock[qMakePair(sysid, lk)].flips.size() >= 6) {
                found[sysid] = QVariantMap{{QStringLiteral("sysid"), sysid}, {QStringLiteral("kind"), QStringLiteral("oneLink")},
                                           {QStringLiteral("by"), QStringLiteral("position")}, {QStringLiteral("links"), _link.value(lk).name},
                                           {QStringLiteral("offsetSec"), 0}};
            }
        }
        for (int i = 0; i < lks.size() && !found.contains(sysid); i++) {
            for (int j = i + 1; j < lks.size(); j++) {
                const Clock &a = _clock[qMakePair(sysid, lks[i])], &b = _clock[qMakePair(sysid, lks[j])];
                if (a.nPos == 0 || b.nPos == 0 || now - a.posRx[0] > 2000 || now - b.posRx[0] > 2000) {
                    continue;
                }
                // one FC over two links lags by at most ~1 s: allow the distance it moves in that time
                const double d = geoDist(a.lat[0], a.lon[0], b.lat[0], b.lon[0]);
                if (d > 6.0 + std::max(a.speed, b.speed) * 1.5) {
                    found[sysid] = QVariantMap{{QStringLiteral("sysid"), sysid}, {QStringLiteral("kind"), QStringLiteral("twoLinks")},
                                               {QStringLiteral("by"), QStringLiteral("position")},
                                               {QStringLiteral("links"), QStringLiteral("%1, %2").arg(_link.value(lks[i]).name, _link.value(lks[j]).name)},
                                               {QStringLiteral("offsetSec"), 0}, {QStringLiteral("distM"), qRound(d)}};
                    break;
                }
            }
        }
    }
    QVariantList dups;
    for (auto it = bySys.cbegin(); it != bySys.cend(); ++it) {
        _dupHits[it.key()] = found.contains(it.key()) ? _dupHits.value(it.key()) + 1 : 0;
    }
    for (auto it = _dupHits.begin(); it != _dupHits.end();) {
        if (!bySys.contains(it.key())) {
            it = _dupHits.erase(it);
            continue;
        }
        if (it.value() >= kHitsToReport && found.contains(it.key())) {
            dups << found.value(it.key());
        }
        ++it;
    }

    // 2. radios on one NETID: two links carrying the same two (or more) vehicles
    QString cross;
    const QList<quintptr> lkeys = _link.keys();
    for (int i = 0; i < lkeys.size() && cross.isEmpty(); i++) {
        for (int j = i + 1; j < lkeys.size(); j++) {
            const auto a = _link[lkeys[i]].sysSeen.keys(), b = _link[lkeys[j]].sysSeen.keys();
            int common = 0;
            for (int s : a) {
                common += b.contains(s) ? 1 : 0;
            }
            if (common >= 2) {
                cross = QStringLiteral("%1, %2").arg(_link[lkeys[i]].name, _link[lkeys[j]].name);
                break;
            }
        }
    }

    // 3. per link summary
    QVariantList links;
    for (auto it = _link.cbegin(); it != _link.cend(); ++it) {
        QVariantList ids;
        QList<int> k = it->sysSeen.keys();
        std::sort(k.begin(), k.end());
        for (int s : k) {
            ids << s;
        }
        QVariantMap m{{QStringLiteral("name"), it->name}, {QStringLiteral("sysids"), ids}};
        if (it->radioRx > 0 && now - it->radioRx < 10000) {
            m[QStringLiteral("rssi")] = it->rssi;
            m[QStringLiteral("remrssi")] = it->remrssi;
            m[QStringLiteral("rxerrors")] = it->rxerrors;
            m[QStringLiteral("fixed")] = it->fixed;
        }
        links << m;
    }

    // v1.3.16: remember which vehicle each link (radio port) carried; tell when that changed since last time
    bool swapChanged = false;
    {
        QSettings st;
        st.beginGroup(QStringLiteral("MLLinkWatch/linkMap"));
        for (auto it = _link.cbegin(); it != _link.cend(); ++it) {
            if (it->name.isEmpty() || it->sysSeen.size() != 1 || !dups.isEmpty()) {
                continue;
            }
            const int now1 = it->sysSeen.constBegin().key();
            const QString key = QString::fromLatin1(it->name.toUtf8().toBase64(QByteArray::Base64UrlEncoding));
            const int was = st.value(key, 0).toInt();
            if (!_swapSeen.contains(it->name)) {
                _swapSeen.insert(it->name);
                if (was > 0 && was != now1) {
                    _swaps << QVariantMap{{QStringLiteral("link"), it->name}, {QStringLiteral("was"), was}, {QStringLiteral("now"), now1}};
                    swapChanged = true;
                    qCWarning(MLLinkWatchLog).noquote() << "MLLINK port" << it->name << "carried vehicle" << was << "last time, now" << now1;
                }
            }
            if (was != now1) {
                st.setValue(key, now1);
            }
        }
        st.endGroup();
    }

    const bool dupChanged = dups != _dupList, other = links != _linkList || cross != _crosstalk || swapChanged;
    if (dupChanged) {
        for (const QVariant &d : dups) {
            const QVariantMap m = d.toMap();
            qCWarning(MLLinkWatchLog).noquote() << "MLDUP sysid" << m.value(QStringLiteral("sysid")).toInt() << m.value(QStringLiteral("kind")).toString()
                                                << m.value(QStringLiteral("links")).toString() << "offset" << m.value(QStringLiteral("offsetSec")).toDouble()
                                                << "by" << m.value(QStringLiteral("by")).toString() << "dist" << m.value(QStringLiteral("distM")).toInt();
        }
        if (dups.isEmpty()) {
            qCWarning(MLLinkWatchLog).noquote() << "MLDUP none";
        }
    }
    if (cross != _crosstalk) {
        qCWarning(MLLinkWatchLog).noquote() << "MLLINK crosstalk" << (cross.isEmpty() ? QStringLiteral("none") : cross);
    }
    {   // log which link carries which vehicles when that changes (not every radio RSSI update)
        QStringList d;
        for (const QVariant &l : links) {
            const QVariantMap m = l.toMap();
            QStringList ids;
            for (const QVariant &s : m.value(QStringLiteral("sysids")).toList()) {
                ids << s.toString();
            }
            d << QStringLiteral("%1[%2]").arg(m.value(QStringLiteral("name")).toString(), ids.join(QLatin1Char(',')));
        }
        const QString desc = d.join(QStringLiteral(" "));
        if (desc != _linkDesc) {
            qCWarning(MLLinkWatchLog).noquote() << "MLLINK links" << (desc.isEmpty() ? QStringLiteral("none") : desc);
            _linkDesc = desc;
        }
    }
    _dupList = dups;
    _linkList = links;
    _crosstalk = cross;
    if (dupChanged || other) {
        emit changed();
    }
}

QString MLLinkWatch::idParamName(int vehicleId) const
{
    Vehicle *v = MultiVehicleManager::instance()->getVehicleById(vehicleId);
    if (!v) {
        return QString();
    }
    return v->apmFirmware() ? QStringLiteral("SYSID_THISMAV") : QStringLiteral("MAV_SYS_ID");
}

QString MLLinkWatch::setVehicleId(int vehicleId, int newId)
{
    Vehicle *v = MultiVehicleManager::instance()->getVehicleById(vehicleId);
    if (!v) {
        return tr("기체를 찾을 수 없습니다");
    }
    if (v->armed()) {
        return tr("시동이 걸린 기체는 ID를 바꿀 수 없습니다");
    }
    if (newId < 1 || newId > 250 || newId == vehicleId) {
        return tr("새 ID는 1~250 사이의 다른 번호여야 합니다");
    }
    if (MultiVehicleManager::instance()->getVehicleById(newId)) {
        return tr("ID %1은(는) 이미 연결된 다른 기체가 쓰고 있습니다").arg(newId);
    }
    if (!_dupList.isEmpty()) {
        return tr("ID가 겹친 기체 2대가 함께 연결되어 있습니다. 한 대만 켜 둔 상태에서 바꾸세요");
    }
    ParameterManager *pm = v->parameterManager();
    if (!pm || !pm->parametersReady()) {
        return tr("파라미터를 아직 받는 중입니다. 잠시 뒤 다시 하세요");
    }
    const QString name = idParamName(vehicleId);
    if (!pm->parameterExists(ParameterManager::defaultComponentId, name)) {
        return tr("이 비행제어기에는 %1 파라미터가 없습니다").arg(name);
    }
    Fact *f = pm->getParameter(ParameterManager::defaultComponentId, name);
    if (!f) {
        return tr("%1 파라미터를 열 수 없습니다").arg(name);
    }
    qCWarning(MLLinkWatchLog).noquote() << "MLLINK set" << name << "vehicle" << vehicleId << "->" << newId << "(operator)";
    f->setRawValue(newId);
    return QString();
}

QString MLLinkWatch::rebootVehicle(int vehicleId)
{
    Vehicle *v = MultiVehicleManager::instance()->getVehicleById(vehicleId);
    if (!v) {
        return tr("기체를 찾을 수 없습니다");
    }
    if (v->armed()) {
        return tr("시동이 걸린 기체는 재부팅할 수 없습니다");
    }
    qCWarning(MLLinkWatchLog).noquote() << "MLLINK reboot vehicle" << vehicleId << "(operator)";
    v->rebootVehicle();
    return QString();
}

void MLLinkWatch::_vehicleRemoved(int id)
{
    _removing = true;
    const int chosen = _chosen;
    // QGC sets the new target 20 ms after vehicleRemoved; act after it
    QTimer::singleShot(80, this, [this, id, chosen]() {
        auto *mvm = MultiVehicleManager::instance();
        Vehicle *now = mvm->activeVehicle();
        const int nowId = now ? now->id() : 0;
        if (chosen != 0 && chosen != id) {
            if (Vehicle *keep = mvm->getVehicleById(chosen)) {
                if (keep != now) {
                    qCWarning(MLLinkWatchLog).noquote() << "MLLINK vehicle" << id << "removed - command target kept on" << chosen << "(QGC had moved it to" << nowId << ")";
                    mvm->setActiveVehicle(keep);
                }
                emit targetKept(id, chosen);
            }
        } else if (chosen == id) {
            qCWarning(MLLinkWatchLog).noquote() << "MLLINK command target" << id << "removed - now" << nowId;
            emit targetLost(id, nowId);
        }
        _chosen = mvm->activeVehicle() ? mvm->activeVehicle()->id() : 0;
        _removing = false;
    });
}

void MLLinkWatch::clearSwaps()
{
    if (_swaps.isEmpty()) {
        return;
    }
    _swaps.clear();
    emit changed();
}

int MLLinkWatch::suggestId(int currentId) const
{
    QSet<int> used;
    for (Vehicle *v : allVehicles()) {
        used.insert(v->id());
    }
    // IDs this PC's other links carried before (another aircraft probably still has it)
    QSettings st;
    st.beginGroup(QStringLiteral("MLLinkWatch/linkMap"));
    QSet<int> remembered;
    for (const QString &k : st.childKeys()) {
        remembered.insert(st.value(k).toInt());
    }
    st.endGroup();
    for (int n = 1; n <= 250; n++) {
        if (n != currentId && !used.contains(n) && !remembered.contains(n)) {
            return n;
        }
    }
    for (int n = 1; n <= 250; n++) {
        if (n != currentId && !used.contains(n)) {
            return n;
        }
    }
    return currentId == 1 ? 2 : 1;
}

QVariantMap MLLinkWatch::paramTable() const
{
    struct P { const char *name; const char *label; bool unique; };
    static const P px4[] = {
        {"MAV_SYS_ID", "기체 ID", true},
        {"COM_RC_IN_MODE", "조종 입력", false},
        {"NAV_RCL_ACT", "조종기 끊김 시 동작", false},
        {"COM_RC_LOSS_T", "조종기 끊김 판정 시간", false},
        {"NAV_DLL_ACT", "GCS 두절 시 동작", false},
        {"COM_DL_LOSS_T", "GCS 두절 판정 시간", false},
        {"COM_LOW_BAT_ACT", "배터리 부족 시 동작", false},
        {"BAT_LOW_THR", "배터리 경고", false},
        {"BAT_CRIT_THR", "배터리 위험", false},
        {"BAT_EMERGEN_THR", "배터리 비상", false},
        {"RTL_RETURN_ALT", "복귀(RTL) 고도", false},
        {"GF_ACTION", "지오펜스 위반 시", false},
        {"SDLOG_MODE", "FC 로그 기록 시작", false},
    };
    static const P apm[] = {
        {"SYSID_THISMAV", "기체 ID", true},
        {"FS_THR_ENABLE", "조종기 끊김 시 동작", false},
        {"FS_THR_VALUE", "조종기 끊김 판정 PWM", false},
        {"FS_GCS_ENABLE", "GCS 두절 시 동작", false},
        {"FS_GCS_TIMEOUT", "GCS 두절 판정 시간", false},
        {"BATT_FS_LOW_ACT", "배터리 부족 시 동작", false},
        {"BATT_FS_CRT_ACT", "배터리 위험 시 동작", false},
        {"BATT_LOW_VOLT", "배터리 경고 전압", false},
        {"BATT_CRT_VOLT", "배터리 위험 전압", false},
        {"RTL_ALT", "복귀(RTL) 고도", false},
        {"FENCE_ACTION", "지오펜스 위반 시", false},
        {"LOG_DISARMED", "시동 전 로그 기록", false},
    };
    QList<Vehicle *> vs = allVehicles();
    std::sort(vs.begin(), vs.end(), [](Vehicle *a, Vehicle *b) { return a->id() < b->id(); });
    QVariantList vehicles;
    for (Vehicle *v : vs) {
        ParameterManager *pm = v->parameterManager();
        vehicles << QVariantMap{{QStringLiteral("sysid"), v->id()}, {QStringLiteral("firmware"), v->apmFirmware() ? QStringLiteral("ArduPilot") : QStringLiteral("PX4")},
                                {QStringLiteral("ready"), pm && pm->parametersReady()}};
    }
    QVariantList rows;
    int diffs = 0;
    auto addRows = [&](const P *list, int n, bool apmRows) {
        bool any = false;
        for (Vehicle *v : vs) {
            any = any || (v->apmFirmware() == apmRows);
        }
        if (!any) {
            return;
        }
        for (int i = 0; i < n; i++) {
            const QString name = QString::fromLatin1(list[i].name);
            QVariantList vals;
            QStringList seen;
            QMap<QString, int> count;
            for (Vehicle *v : vs) {
                QString t;
                ParameterManager *pm = v->parameterManager();
                if (v->apmFirmware() != apmRows) {
                    t = QString();                                  // other firmware: not applicable
                } else if (!pm || !pm->parametersReady()) {
                    t = QStringLiteral("…");                        // still loading
                } else if (!pm->parameterExists(ParameterManager::defaultComponentId, name)) {
                    t = QStringLiteral("없음");
                } else if (Fact *f = pm->getParameter(ParameterManager::defaultComponentId, name)) {
                    t = f->enumOrValueString();
                    const QString u = f->cookedUnits();
                    if (!u.isEmpty() && !f->enumStrings().contains(t)) {
                        t += QLatin1Char(' ') + u;
                    }
                    seen << t;
                    count[t]++;
                }
                vals << t;
            }
            const bool unique = list[i].unique;
            bool differs = false;
            QString note;
            if (unique) {
                for (auto c = count.cbegin(); c != count.cend(); ++c) {
                    if (c.value() > 1) {
                        differs = true;
                        note = QStringLiteral("같은 ID — 다르게 바꿔야 함");
                    }
                }
            } else if (count.size() > 1) {
                differs = true;
                note = QStringLiteral("기체마다 다름 — 의도한 것인지 확인");
            }
            diffs += differs ? 1 : 0;
            rows << QVariantMap{{QStringLiteral("name"), name}, {QStringLiteral("label"), QString::fromUtf8(list[i].label)},
                                {QStringLiteral("values"), vals}, {QStringLiteral("differs"), differs}, {QStringLiteral("note"), note},
                                {QStringLiteral("firmware"), apmRows ? QStringLiteral("ArduPilot") : QStringLiteral("PX4")}};
        }
    };
    addRows(px4, int(sizeof(px4) / sizeof(px4[0])), false);
    addRows(apm, int(sizeof(apm) / sizeof(apm[0])), true);
    return QVariantMap{{QStringLiteral("vehicles"), vehicles}, {QStringLiteral("rows"), rows}, {QStringLiteral("diffCount"), diffs}};
}
