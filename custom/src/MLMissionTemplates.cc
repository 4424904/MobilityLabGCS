#include "MLMissionTemplates.h"

#include "MissionItem.h"
#include "MissionManager.h"
#include "MultiVehicleManager.h"
#include "QGCLoggingCategory.h"
#include "QmlObjectListModel.h"
#include "Vehicle.h"

#include <QtCore/QTimer>
#include <QtCore/QtMath>

#include <algorithm>
#include <functional>
#include <memory>

QGC_LOGGING_CATEGORY(MLMissionTplLog, "MobilityLab.MissionTemplates")

namespace {
constexpr double kSiteAltLimit = 25.0;      // test-site altitude rule (warning, not a block)
constexpr double kNearM = 8.0;              // paths of two vehicles closer than this (horizontal) are reported
constexpr double kFarM = 200.0;             // a waypoint farther than this from the centre is reported
constexpr double kClimb = 1.5, kSink = 1.0; // m/s, for the time estimate

double segDist(double ax, double ay, double bx, double by, double px, double py)
{
    const double dx = bx - ax, dy = by - ay;
    const double l2 = dx * dx + dy * dy;
    double t = l2 > 0 ? ((px - ax) * dx + (py - ay) * dy) / l2 : 0;
    t = qBound(0.0, t, 1.0);
    return qHypot(ax + t * dx - px, ay + t * dy - py);
}
double segSeg(double ax, double ay, double bx, double by, double cx, double cy, double dx, double dy)
{
    // proper intersection → 0
    auto cross = [](double ox, double oy, double px, double py, double qx, double qy) { return (px - ox) * (qy - oy) - (py - oy) * (qx - ox); };
    const double d1 = cross(cx, cy, dx, dy, ax, ay), d2 = cross(cx, cy, dx, dy, bx, by);
    const double d3 = cross(ax, ay, bx, by, cx, cy), d4 = cross(ax, ay, bx, by, dx, dy);
    if (((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))) return 0;
    return std::min({segDist(ax, ay, bx, by, cx, cy), segDist(ax, ay, bx, by, dx, dy), segDist(cx, cy, dx, dy, ax, ay), segDist(cx, cy, dx, dy, bx, by)});
}
}

MLMissionTemplates::MLMissionTemplates(QObject *parent)
    : QObject(parent)
{
}

QList<MLMissionTemplates::Tpl> MLMissionTemplates::_all() const
{
    return {
        // 1 vehicle
        {QStringLiteral("t1_hover"), 1, tr("제자리 호버링 시험"), tr("이륙 지점 위에서 30초 정지 후 그 자리에 착륙. 첫 비행·진동·자세 확인용")},
        {QStringLiteral("t1_square"), 1, tr("사각 순찰"), tr("한 변 40 m 사각형을 한 바퀴. 기본 경로 비행 확인용")},
        {QStringLiteral("t1_circle"), 1, tr("원 선회"), tr("반지름 25 m 원을 한 바퀴(16개 경로점). 선회 비행 확인용")},
        {QStringLiteral("t1_lineback"), 1, tr("직선 왕복"), tr("앞으로 60 m 직선을 두 번 왕복. 속도·정지 정확도 확인용")},
        {QStringLiteral("t1_fig8"), 1, tr("8자 비행"), tr("반지름 15 m 원 두 개로 8자. 좌우 선회 확인용")},
        {QStringLiteral("t1_grid"), 1, tr("격자 측량"), tr("60 × 40 m 구역을 10 m 간격으로 왕복. 측량·방제 경로 예시")},
        {QStringLiteral("t1_altsteps"), 1, tr("고도 단계 시험"), tr("중심 위에서 기준 고도, +4 m, +8 m에 10초씩 정지. 고도 유지 확인용")},
        {QStringLiteral("t1_star"), 1, tr("별 모양"), tr("반지름 30 m 별 모양 5개 꼭짓점. 급선회 확인용")},
        // 2 vehicles
        {QStringLiteral("t2_parallel"), 2, tr("나란히 직선 왕복"), tr("15 m 떨어진 두 직선을 같이 왕복. 2대 동시 운용 첫 시험용")},
        {QStringLiteral("t2_circle_opp"), 2, tr("같은 원, 반대편 출발"), tr("반지름 30 m 원을 서로 반대편에서 출발해 같은 방향으로 두 바퀴")},
        {QStringLiteral("t2_split_grid"), 2, tr("구역 나눠 격자"), tr("80 × 40 m 구역을 좌우로 나눠 각자 격자 왕복. 넓은 구역 분담 예시")},
        {QStringLiteral("t2_side_squares"), 2, tr("좌우 사각 순찰"), tr("좌우에 한 변 30 m 사각형을 하나씩 순찰")},
        {QStringLiteral("t2_cross"), 2, tr("교차 경로 (고도 분리)"), tr("두 대의 대각선 경로가 중심에서 교차 — 고도 층으로 분리되는지 확인하는 시험용")},
        {QStringLiteral("t2_concentric"), 2, tr("동심원 선회"), tr("반지름 20 m, 35 m 원을 하나씩 선회")},
        // 3 vehicles
        {QStringLiteral("t3_tri_squares"), 3, tr("삼각 배치 순찰"), tr("삼각형 꼭짓점 세 곳에서 한 변 20 m 사각형을 각자 순찰")},
        {QStringLiteral("t3_split_grid"), 3, tr("3구역 나눠 격자"), tr("90 × 40 m 구역을 세 줄로 나눠 각자 격자 왕복")},
        {QStringLiteral("t3_concentric"), 3, tr("동심원 선회"), tr("반지름 15, 27, 39 m 원을 하나씩 선회")},
        {QStringLiteral("t3_radial"), 3, tr("방사 왕복 (120° 간격)"), tr("중심 바깥 10 m에서 45 m까지 세 방향으로 두 번 왕복")},
        {QStringLiteral("t3_circle_phase"), 3, tr("같은 원 120° 간격"), tr("반지름 35 m 원을 120° 간격으로 출발해 같은 방향으로 두 바퀴")},
        {QStringLiteral("t3_abreast"), 3, tr("나란히 3열 왕복"), tr("15 m 간격 세 직선을 같이 왕복")},
        // 4 vehicles
        {QStringLiteral("t4_quad_grid"), 4, tr("4구역 격자"), tr("80 × 80 m 구역을 네 칸으로 나눠 각자 격자 왕복")},
        {QStringLiteral("t4_corner_squares"), 4, tr("네 모서리 순찰"), tr("네 모서리에서 한 변 20 m 사각형을 각자 순찰")},
        {QStringLiteral("t4_concentric"), 4, tr("동심원 선회"), tr("반지름 15, 25, 35, 45 m 원을 하나씩 선회")},
        {QStringLiteral("t4_radial"), 4, tr("4방향 방사 왕복"), tr("중심 바깥 10 m에서 45 m까지 네 방향으로 두 번 왕복")},
        {QStringLiteral("t4_circle_phase"), 4, tr("같은 원 90° 간격"), tr("반지름 40 m 원을 90° 간격으로 출발해 같은 방향으로 두 바퀴")},
        {QStringLiteral("t4_diamond"), 4, tr("다이아몬드 배치 선회"), tr("중심에서 40 m 떨어진 네 곳에서 반지름 10 m 원을 각자 두 바퀴")},
        {QStringLiteral("t4_abreast"), 4, tr("나란히 4열 왕복"), tr("15 m 간격 네 직선을 같이 왕복")},
    };
}

QList<MLMissionTemplates::Path> MLMissionTemplates::_slots(const QString &id, double s) const
{
    auto wp = [](double x, double y, double hold = 0, double dz = 0) { Wp w; w.x = x; w.y = y; w.hold = hold; w.dz = dz; return w; };
    auto square = [&](double cx, double cy, double side) {
        const double h = side * s / 2;
        return Path{wp(cx - h, cy - h), wp(cx - h, cy + h), wp(cx + h, cy + h), wp(cx + h, cy - h), wp(cx - h, cy - h)};
    };
    auto circle = [&](double cx, double cy, double r, int n, double phaseDeg, int laps) {
        Path p;
        for (int i = 0; i <= n * laps; i++) {
            const double a = qDegreesToRadians(phaseDeg + 360.0 * i / n);   // clockwise from "forward"
            p << wp(cx + r * s * qSin(a), cy + r * s * qCos(a));
        }
        return p;
    };
    auto grid = [&](double x0, double x1, double y0, double y1, double sp) {
        Path p;
        int k = 0;
        for (double x = x0 * s; x <= x1 * s + 0.01; x += sp * s, k++) {
            if (k % 2 == 0) { p << wp(x, y0 * s) << wp(x, y1 * s); }
            else { p << wp(x, y1 * s) << wp(x, y0 * s); }
        }
        return p;
    };
    auto lineback = [&](double x, double y0, double y1, int reps) {
        Path p;
        for (int i = 0; i < reps; i++) { p << wp(x * s, y0 * s, 2) << wp(x * s, y1 * s, 2); }
        p << wp(x * s, y0 * s);
        return p;
    };
    auto radial = [&](double angDeg, double r0, double r1, int reps) {
        const double a = qDegreesToRadians(angDeg);
        Path p;
        for (int i = 0; i < reps; i++) {
            p << wp(r0 * s * qSin(a), r0 * s * qCos(a), 2) << wp(r1 * s * qSin(a), r1 * s * qCos(a), 2);
        }
        p << wp(r0 * s * qSin(a), r0 * s * qCos(a));
        return p;
    };

    if (id == QLatin1String("t1_hover")) { Wp w = wp(0, 0, 30); w.homeRel = true; return {Path{w}}; }
    if (id == QLatin1String("t1_square")) return {square(0, 0, 40)};
    if (id == QLatin1String("t1_circle")) return {circle(0, 0, 25, 16, 0, 1)};
    if (id == QLatin1String("t1_lineback")) return {lineback(0, -30, 30, 2)};
    if (id == QLatin1String("t1_fig8")) {
        Path p = circle(0, 15, 15, 12, 180, 1);
        Path q;
        for (int i = 0; i <= 12; i++) {           // lower loop the other way round
            const double a = qDegreesToRadians(-360.0 * i / 12);
            q << wp(15 * s * qSin(a), (-15 + 15 * qCos(a)) * s);
        }
        return {p + q};
    }
    if (id == QLatin1String("t1_grid")) return {grid(-30, 30, -20, 20, 10)};
    if (id == QLatin1String("t1_altsteps")) return {Path{wp(0, 0, 10, 0), wp(0, 0, 10, 4), wp(0, 0, 10, 8), wp(0, 0, 2, 0)}};
    if (id == QLatin1String("t1_star")) {
        Path p;
        for (int i = 0; i <= 5; i++) {
            const double a = qDegreesToRadians(144.0 * i);
            p << wp(30 * s * qSin(a), 30 * s * qCos(a));
        }
        return {p};
    }
    if (id == QLatin1String("t2_parallel")) return {lineback(-7.5, -30, 30, 2), lineback(7.5, -30, 30, 2)};
    if (id == QLatin1String("t2_circle_opp")) return {circle(0, 0, 30, 16, 0, 2), circle(0, 0, 30, 16, 180, 2)};
    if (id == QLatin1String("t2_split_grid")) return {grid(-37.5, -2.5, -20, 20, 10), grid(2.5, 37.5, -20, 20, 10)};
    if (id == QLatin1String("t2_side_squares")) return {square(-25, 0, 30), square(25, 0, 30)};
    if (id == QLatin1String("t2_cross")) {
        return {Path{wp(-30 * s, -30 * s, 2), wp(30 * s, 30 * s, 2), wp(-30 * s, -30 * s)},
                Path{wp(-30 * s, 30 * s, 2), wp(30 * s, -30 * s, 2), wp(-30 * s, 30 * s)}};
    }
    if (id == QLatin1String("t2_concentric")) return {circle(0, 0, 20, 12, 0, 1), circle(0, 0, 35, 16, 180, 1)};
    if (id == QLatin1String("t3_tri_squares")) {
        QList<Path> r;
        for (double a : {0.0, 120.0, 240.0}) r << square(35 * qSin(qDegreesToRadians(a)), 35 * qCos(qDegreesToRadians(a)), 20);
        return r;
    }
    if (id == QLatin1String("t3_split_grid")) return {grid(-42.5, -17.5, -20, 20, 12.5), grid(-12.5, 12.5, -20, 20, 12.5), grid(17.5, 42.5, -20, 20, 12.5)};
    if (id == QLatin1String("t3_concentric")) return {circle(0, 0, 15, 12, 0, 1), circle(0, 0, 27, 16, 120, 1), circle(0, 0, 39, 16, 240, 1)};
    if (id == QLatin1String("t3_radial")) return {radial(0, 10, 45, 2), radial(120, 10, 45, 2), radial(240, 10, 45, 2)};
    if (id == QLatin1String("t3_circle_phase")) return {circle(0, 0, 35, 18, 0, 2), circle(0, 0, 35, 18, 120, 2), circle(0, 0, 35, 18, 240, 2)};
    if (id == QLatin1String("t3_abreast")) return {lineback(-15, -30, 30, 2), lineback(0, -30, 30, 2), lineback(15, -30, 30, 2)};
    if (id == QLatin1String("t4_quad_grid")) {
        return {grid(-37.5, -2.5, 2.5, 37.5, 10), grid(2.5, 37.5, 2.5, 37.5, 10), grid(-37.5, -2.5, -37.5, -2.5, 10), grid(2.5, 37.5, -37.5, -2.5, 10)};
    }
    if (id == QLatin1String("t4_corner_squares")) return {square(-30, 30, 20), square(30, 30, 20), square(-30, -30, 20), square(30, -30, 20)};
    if (id == QLatin1String("t4_concentric")) {
        return {circle(0, 0, 15, 12, 0, 1), circle(0, 0, 25, 16, 90, 1), circle(0, 0, 35, 16, 180, 1), circle(0, 0, 45, 20, 270, 1)};
    }
    if (id == QLatin1String("t4_radial")) return {radial(0, 10, 45, 2), radial(90, 10, 45, 2), radial(180, 10, 45, 2), radial(270, 10, 45, 2)};
    if (id == QLatin1String("t4_circle_phase")) {
        return {circle(0, 0, 40, 20, 0, 2), circle(0, 0, 40, 20, 90, 2), circle(0, 0, 40, 20, 180, 2), circle(0, 0, 40, 20, 270, 2)};
    }
    if (id == QLatin1String("t4_diamond")) return {circle(0, 40, 10, 10, 0, 2), circle(40, 0, 10, 10, 0, 2), circle(0, -40, 10, 10, 0, 2), circle(-40, 0, 10, 10, 0, 2)};
    if (id == QLatin1String("t4_abreast")) return {lineback(-22.5, -30, 30, 2), lineback(-7.5, -30, 30, 2), lineback(7.5, -30, 30, 2), lineback(22.5, -30, 30, 2)};
    return {};
}

QVariantList MLMissionTemplates::templates(int n) const
{
    QVariantList r;
    for (const Tpl &t : _all()) {
        if (t.n == n) {
            r.append(QVariantMap{{QStringLiteral("id"), t.id}, {QStringLiteral("n"), t.n}, {QStringLiteral("title"), t.title}, {QStringLiteral("desc"), t.desc}});
        }
    }
    return r;
}

Vehicle *MLMissionTemplates::_vehicle(int sysid) const
{
    return MultiVehicleManager::instance()->getVehicleById(sysid);
}

void MLMissionTemplates::_toLatLon(const Plan &p, double x, double y, double heading, double *lat, double *lon) const
{
    // pattern frame (x right, y forward along heading) → east / north → lat / lon
    const double h = qDegreesToRadians(heading);
    const double e = x * qCos(h) + y * qSin(h);
    const double n = -x * qSin(h) + y * qCos(h);
    *lat = p.lat0 + n / 111320.0;
    *lon = p.lon0 + e / (111320.0 * qCos(qDegreesToRadians(p.lat0)));
}

MLMissionTemplates::Plan MLMissionTemplates::_plan(const QString &id, const QVariantMap &params, const QVariantList &sysids) const
{
    Plan p;
    const Tpl *tpl = nullptr;
    const QList<Tpl> all = _all();
    for (const Tpl &t : all) {
        if (t.id == id) tpl = &t;
    }
    if (!tpl) {
        p.errors << tr("예시 미션을 고르세요");
        return p;
    }
    const double scale = qBound(0.5, params.value(QStringLiteral("scale"), 1.0).toDouble(), 2.0);
    const double baseAlt = qBound(5.0, params.value(QStringLiteral("baseAlt"), 12.0).toDouble(), 60.0);
    const double altStep = qBound(3.0, params.value(QStringLiteral("altStep"), 4.0).toDouble(), 10.0);
    const double speed = qBound(1.0, params.value(QStringLiteral("speed"), 3.0).toDouble(), 10.0);
    const double heading = params.value(QStringLiteral("heading"), 0.0).toDouble();

    QList<int> ids;
    for (const QVariant &v : sysids) ids << v.toInt();
    std::sort(ids.begin(), ids.end());
    if (ids.size() != tpl->n) {
        p.errors << tr("이 미션은 기체 %1대용입니다 (선택 %2대)").arg(tpl->n).arg(ids.size());
        return p;
    }
    // where each vehicle is now (its launch point)
    struct Pos { int id; double lat, lon; };
    QList<Pos> pos;
    for (int sid : ids) {
        Vehicle *v = _vehicle(sid);
        if (!v) { p.errors << tr("UAV %1 연결 안 됨").arg(sid, 2, 10, QLatin1Char('0')); continue; }
        QGeoCoordinate c = v->homePosition();
        if (!c.isValid()) c = v->coordinate();
        if (!c.isValid()) { p.errors << tr("UAV %1 위치 없음 (GPS 수신 확인)").arg(sid, 2, 10, QLatin1Char('0')); continue; }
        pos << Pos{sid, c.latitude(), c.longitude()};
    }
    if (!p.errors.isEmpty()) return p;
    const double cLat = params.value(QStringLiteral("centerLat"), 0.0).toDouble();
    const double cLon = params.value(QStringLiteral("centerLon"), 0.0).toDouble();
    if (cLat != 0.0 || cLon != 0.0) {
        p.lat0 = cLat; p.lon0 = cLon;
    } else {
        for (const Pos &q : pos) { p.lat0 += q.lat / pos.size(); p.lon0 += q.lon / pos.size(); }
    }
    const QList<Path> slotPaths = _slots(id, scale);
    // launch points in the pattern frame
    const double h = qDegreesToRadians(heading);
    QList<QPair<double, double>> homes;
    for (const Pos &q : pos) {
        const double n = (q.lat - p.lat0) * 111320.0;
        const double e = (q.lon - p.lon0) * 111320.0 * qCos(qDegreesToRadians(p.lat0));
        homes << qMakePair(e * qCos(h) - n * qSin(h), e * qSin(h) + n * qCos(h));
    }
    // vehicle → slot: the assignment with the shortest total way from launch point to the slot's first waypoint
    QList<int> perm, best;
    for (int i = 0; i < ids.size(); i++) perm << i;
    double bestSum = 1e18;
    do {
        double sum = 0;
        for (int i = 0; i < ids.size(); i++) {
            const Wp &f = slotPaths[perm[i]].first();
            sum += f.homeRel ? 0 : qHypot(f.x - homes[i].first, f.y - homes[i].second);
        }
        if (sum < bestSum) { bestSum = sum; best = perm; }
    } while (std::next_permutation(perm.begin(), perm.end()));

    double maxAlt = 0;
    for (int i = 0; i < ids.size(); i++) {
        Plan::V v;
        v.sysid = ids[i];
        v.layer = i;
        v.alt = baseAlt + altStep * i;
        v.hx = homes[i].first; v.hy = homes[i].second;
        v.hlat = pos[i].lat; v.hlon = pos[i].lon;
        v.path = slotPaths[best[i]];
        for (Wp &w : v.path) {
            if (w.homeRel) { w.x += v.hx; w.y += v.hy; }
            maxAlt = qMax(maxAlt, v.alt + w.dz);
            p.extent = qMax(p.extent, qHypot(w.x, w.y));
        }
        // length and time: launch point → path → launch point, holds, climb and descent
        double len = 0, holds = 0;
        double px = v.hx, py = v.hy, pz = v.alt;
        for (const Wp &w : v.path) {
            len += qHypot(w.x - px, w.y - py) + qAbs(v.alt + w.dz - pz);
            px = w.x; py = w.y; pz = v.alt + w.dz;
            holds += w.hold;
        }
        len += qHypot(v.hx - px, v.hy - py);
        v.length = len;
        v.seconds = v.alt / kClimb + len / speed + holds + v.alt / kSink + 3.0 * v.path.size();
        p.seconds = qMax(p.seconds, v.seconds);
        p.v << v;
    }
    // checks
    if (maxAlt > kSiteAltLimit) {
        p.warnings << tr("최고 고도 %1 m — 시험장 고도 기준(25 m 이하)을 확인하세요").arg(maxAlt, 0, 'f', 0);
    }
    if (p.extent > kFarM) {
        p.warnings << tr("중심에서 %1 m까지 갑니다 — 비행 구역 안인지 확인하세요").arg(p.extent, 0, 'f', 0);
    }
    for (int a = 0; a < p.v.size(); a++) {
        for (int b = a + 1; b < p.v.size(); b++) {
            const Plan::V &A = p.v[a], &B = p.v[b];
            auto line = [](const Plan::V &V) {
                QList<QPair<double, double>> l;
                l << qMakePair(V.hx, V.hy);
                for (const Wp &w : V.path) l << qMakePair(w.x, w.y);
                l << qMakePair(V.hx, V.hy);
                return l;
            };
            const auto la = line(A), lb = line(B);
            double dmin = 1e18;
            for (int i = 0; i + 1 < la.size(); i++) {
                for (int j = 0; j + 1 < lb.size(); j++) {
                    dmin = qMin(dmin, segSeg(la[i].first, la[i].second, la[i + 1].first, la[i + 1].second, lb[j].first, lb[j].second, lb[j + 1].first, lb[j + 1].second));
                }
            }
            const double dz = qAbs(A.alt - B.alt);
            if (dmin < kNearM) {
                if (dz < 3.0) {
                    p.errors << tr("UAV %1·%2 경로가 수평 %3 m까지 가깝고 고도 차가 %4 m뿐입니다").arg(A.sysid, 2, 10, QLatin1Char('0')).arg(B.sysid, 2, 10, QLatin1Char('0')).arg(dmin, 0, 'f', 0).arg(dz, 0, 'f', 0);
                } else {
                    p.warnings << tr("UAV %1·%2 경로가 수평 %3 m까지 가까워집니다 — 고도 %4 m 차로 분리").arg(A.sysid, 2, 10, QLatin1Char('0')).arg(B.sysid, 2, 10, QLatin1Char('0')).arg(dmin, 0, 'f', 0).arg(dz, 0, 'f', 0);
                }
            }
            // a path over the other vehicle's launch point (it climbs / descends through the layers there)
            auto overHome = [&](const QList<QPair<double, double>> &l, const Plan::V &O) {
                double d = 1e18;
                for (int i = 1; i + 2 < l.size(); i++) d = qMin(d, segDist(l[i].first, l[i].second, l[i + 1].first, l[i + 1].second, O.hx, O.hy));
                return d;
            };
            if (overHome(la, B) < kNearM) {
                p.warnings << tr("UAV %1 경로가 UAV %2 이륙 지점 위를 지납니다 — 이착륙을 따로 하세요").arg(A.sysid, 2, 10, QLatin1Char('0')).arg(B.sysid, 2, 10, QLatin1Char('0'));
            }
            if (overHome(lb, A) < kNearM) {
                p.warnings << tr("UAV %1 경로가 UAV %2 이륙 지점 위를 지납니다 — 이착륙을 따로 하세요").arg(B.sysid, 2, 10, QLatin1Char('0')).arg(A.sysid, 2, 10, QLatin1Char('0'));
            }
        }
    }
    for (const Plan::V &v : p.v) {
        Vehicle *veh = _vehicle(v.sysid);
        if (veh && (veh->armed() || veh->flying())) {
            p.errors << tr("UAV %1 시동이 걸려 있거나 비행 중 — 지상에서 시동을 끈 상태로 보내세요").arg(v.sysid, 2, 10, QLatin1Char('0'));
        }
    }
    p.ok = p.errors.isEmpty();
    return p;
}

QVariantMap MLMissionTemplates::preview(const QString &id, const QVariantMap &params, const QVariantList &sysids) const
{
    const Plan p = _plan(id, params, sysids);
    const double h = qDegreesToRadians(params.value(QStringLiteral("heading"), 0.0).toDouble());
    auto en = [h](double x, double y) {
        return QVariantMap{{QStringLiteral("x"), x * qCos(h) + y * qSin(h)}, {QStringLiteral("y"), -x * qSin(h) + y * qCos(h)}};
    };
    QVariantList vs;
    for (const Plan::V &v : p.v) {
        QVariantList path;
        path << en(v.hx, v.hy);
        for (const Wp &w : v.path) path << en(w.x, w.y);
        path << en(v.hx, v.hy);
        vs.append(QVariantMap{{QStringLiteral("sysid"), v.sysid}, {QStringLiteral("layer"), v.layer}, {QStringLiteral("alt"), v.alt},
                              {QStringLiteral("path"), path}, {QStringLiteral("home"), en(v.hx, v.hy)},
                              {QStringLiteral("lengthM"), qRound(v.length)}, {QStringLiteral("seconds"), qRound(v.seconds)},
                              {QStringLiteral("items"), v.path.size() + 5}});
    }
    return QVariantMap{{QStringLiteral("ok"), p.ok}, {QStringLiteral("errors"), p.errors}, {QStringLiteral("warnings"), p.warnings},
                       {QStringLiteral("vehicles"), vs}, {QStringLiteral("seconds"), qRound(p.seconds)}, {QStringLiteral("extent"), qRound(p.extent)},
                       {QStringLiteral("center"), QVariantMap{{QStringLiteral("lat"), p.lat0}, {QStringLiteral("lon"), p.lon0}}}};
}

bool MLMissionTemplates::send(const QString &id, const QVariantMap &params, const QVariantList &sysids)
{
    if (!_busy.isEmpty()) return false;
    _sending = _plan(id, params, sysids);
    if (!_sending.ok) {
        qCWarning(MLMissionTplLog).noquote() << "MLMISSION refused" << id << _sending.errors.join(QStringLiteral(" | "));
        return false;
    }
    _sendHeading = params.value(QStringLiteral("heading"), 0.0).toDouble();
    const double speed = qBound(1.0, params.value(QStringLiteral("speed"), 3.0).toDouble(), 10.0);
    _lastTemplate = id;
    _sent.clear();
    _sentCount.clear();
    QList<int> queue;
    for (const Plan::V &v : _sending.v) queue << v.sysid;
    _sendSpeed = speed;
    qCWarning(MLMissionTplLog).noquote() << "MLMISSION send" << id << "vehicles" << queue.size();
    _sendNext(queue, true);
    return true;
}

void MLMissionTemplates::_sendNext(QList<int> queue, bool ok)
{
    if (queue.isEmpty()) {
        _busy.clear();
        qCWarning(MLMissionTplLog).noquote() << "MLMISSION done" << _lastTemplate << (ok ? "ok" : "failed");
        emit changed();
        emit allSent(ok);
        return;
    }
    const int sid = queue.takeFirst();
    const Plan::V *pv = nullptr;
    for (const Plan::V &v : _sending.v) if (v.sysid == sid) pv = &v;
    Vehicle *veh = _vehicle(sid);
    auto record = [this, sid](bool good, int items, const QString &msg) {
        _sent.append(QVariantMap{{QStringLiteral("sysid"), sid}, {QStringLiteral("template"), _lastTemplate}, {QStringLiteral("items"), items},
                                 {QStringLiteral("ok"), good}, {QStringLiteral("message"), msg}});
        if (good) _sentCount.insert(sid, items);
        qCWarning(MLMissionTplLog).noquote() << "MLMISSION vehicle" << sid << (good ? "ok" : "failed") << items << msg;
    };
    if (!pv || !veh || veh->armed() || veh->flying()) {
        record(false, 0, tr("보낼 수 없음 (연결·시동 상태)"));
        _sendNext(queue, false);
        return;
    }
    MissionManager *mm = veh->missionManager();
    if (mm->inProgress()) {
        record(false, 0, tr("미션 송수신이 진행 중 — 잠시 후 다시"));
        _sendNext(queue, false);
        return;
    }
    _busy = tr("UAV %1 보내는 중").arg(sid, 2, 10, QLatin1Char('0'));
    emit changed();

    // items: 0 planned home, speed, takeoff over the launch point, the pattern at this vehicle's layer, back over
    // the launch point, land there
    QList<MissionItem *> items;
    int seq = 0;
    items << new MissionItem(seq++, MAV_CMD_NAV_WAYPOINT, MAV_FRAME_GLOBAL, 0, 0, 0, 0, pv->hlat, pv->hlon, 0, true, false);
    items << new MissionItem(seq++, MAV_CMD_DO_CHANGE_SPEED, MAV_FRAME_MISSION, 1, _sendSpeed, -1, 0, 0, 0, 0, true, false);
    items << new MissionItem(seq++, MAV_CMD_NAV_TAKEOFF, MAV_FRAME_GLOBAL_RELATIVE_ALT, 0, 0, 0, qQNaN(), pv->hlat, pv->hlon, pv->alt, true, false);
    for (const Wp &w : pv->path) {
        double lat, lon;
        _toLatLon(_sending, w.x, w.y, _sendHeading, &lat, &lon);
        items << new MissionItem(seq++, MAV_CMD_NAV_WAYPOINT, MAV_FRAME_GLOBAL_RELATIVE_ALT, w.hold, 0, 0, qQNaN(), lat, lon, pv->alt + w.dz, true, false);
    }
    items << new MissionItem(seq++, MAV_CMD_NAV_WAYPOINT, MAV_FRAME_GLOBAL_RELATIVE_ALT, 0, 0, 0, qQNaN(), pv->hlat, pv->hlon, pv->alt, true, false);
    items << new MissionItem(seq++, MAV_CMD_NAV_LAND, MAV_FRAME_GLOBAL_RELATIVE_ALT, 0, 0, 0, qQNaN(), pv->hlat, pv->hlon, 0, true, false);
    const int expect = items.size() - 1;

    QPointer<Vehicle> v = veh;
    auto conn = std::make_shared<QMetaObject::Connection>();
    auto timer = std::make_shared<QTimer>();
    timer->setSingleShot(true);
    auto finish = [this, conn, timer, queue, ok, record](bool good, int got, const QString &msg) {
        QObject::disconnect(*conn);
        timer->stop();
        record(good, got, msg);
        QTimer::singleShot(0, this, [this, queue, ok, good]() { _sendNext(queue, ok && good); });
    };
    connect(timer.get(), &QTimer::timeout, this, [finish]() { finish(false, 0, tr("30초 안에 끝나지 않음")); });
    *conn = connect(mm, &PlanManager::sendComplete, this, [this, v, expect, finish, conn](bool error) {
        QObject::disconnect(*conn);
        if (error || !v) {
            finish(false, 0, tr("기체가 받지 않음 (거부·통신)"));
            return;
        }
        // read back and compare the count
        *conn = connect(v->missionManager(), &PlanManager::newMissionItemsAvailable, this, [v, expect, finish](bool) {
            const int got = v ? static_cast<int>(v->missionManager()->missionItems().size()) : -1;
            if (got != expect) finish(false, got, tr("다시 읽은 개수가 다름 (%1 / %2)").arg(got).arg(expect));
            else finish(true, got, tr("올림 확인 (%1개)").arg(got));
        });
        QTimer::singleShot(500, this, [v]() { if (v) v->missionManager()->loadFromVehicle(); });
    });
    timer->start(30000);
    mm->writeMissionItems(items);
}

void MLMissionTemplates::clearSent()
{
    _sent.clear();
    _sentCount.clear();
    emit changed();
}

bool MLMissionTemplates::holdsSent(int sysid) const
{
    Vehicle *v = _vehicle(sysid);
    return v && _sentCount.contains(sysid) && v->missionManager()->missionItems().size() == _sentCount.value(sysid);
}
