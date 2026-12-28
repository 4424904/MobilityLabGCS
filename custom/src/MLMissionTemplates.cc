#include "MLMissionTemplates.h"

#include "MissionItem.h"
#include "MissionManager.h"
#include "MultiVehicleManager.h"
#include "QGCLoggingCategory.h"
#include "QmlObjectListModel.h"
#include "Vehicle.h"
#include "VehicleLinkManager.h"
#include "Fact.h"
#include "FirmwarePlugin.h"
#include "MissionController.h"
#include "SimpleMissionItem.h"
#include "SpeedSection.h"
#include "ComplexMissionItem.h"
#include "QmlObjectListModel.h"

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
constexpr double kSyncHold = 120.0;         // formation: wait at the start point for [편대 출발] at most this long (s)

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
        // v1.3.19+ 화려한 비행 (1대)
        {QStringLiteral("t1_spiral"), 1, tr("나선 상승"), tr("반지름 20 m 원을 두 바퀴 돌며 8 m 상승"), QStringLiteral("show")},
        {QStringLiteral("t1_heart"), 1, tr("하트 그리기"), tr("폭 약 50 m 하트 모양 한 바퀴"), QStringLiteral("show")},
        {QStringLiteral("t1_lemni"), 1, tr("무한대(∞) 곡선"), tr("폭 60 m 무한대 기호 모양을 부드럽게 한 바퀴"), QStringLiteral("show")},
        {QStringLiteral("t1_rose"), 1, tr("네 잎 꽃"), tr("반지름 25 m 꽃잎 네 장을 차례로 그림 (중심을 여러 번 지남)"), QStringLiteral("show")},
        {QStringLiteral("t1_slalom"), 1, tr("슬라럼"), tr("80 m 직선을 따라 좌우 10 m 지그재그 후 곧장 복귀"), QStringLiteral("show")},
        // 편대 비행 (구간마다 모든 기체가 같은 시간에 도착하도록 기체별 속도를 맞춤)
        {QStringLiteral("f2_square"), 2, tr("편대 사각 이동"), tr("10 m 간격 나란히 대형을 유지한 채 한 변 40 m 사각형을 이동"), QStringLiteral("formation"), true},
        {QStringLiteral("f2_orbit_move"), 2, tr("서로 돌며 전진"), tr("두 대가 반지름 8 m로 서로 마주 돌면서 60 m 전진했다가 돌아옴"), QStringLiteral("formation"), true},
        {QStringLiteral("f2_heart"), 2, tr("둘이서 하트"), tr("하트의 왼쪽·오른쪽 반을 한 대씩 동시에 그림 (6 m 띄움)"), QStringLiteral("formation"), true},
        {QStringLiteral("f2_helix"), 2, tr("숨쉬는 원 (마주 보기)"), tr("같은 원의 반대편에서 돌며 반지름이 15 m ↔ 30 m로 커졌다 작아짐"), QStringLiteral("formation"), true},
        {QStringLiteral("f2_mirror"), 2, tr("거울 원"), tr("좌우 두 원을 거울처럼 반대 방향으로 동시에 두 바퀴 (가장 가까울 때 12 m)"), QStringLiteral("formation"), true},
        {QStringLiteral("f3_tri_square"), 3, tr("삼각 편대 사각 이동"), tr("삼각 대형을 유지한 채 한 변 50 m 사각형을 이동"), QStringLiteral("formation"), true},
        {QStringLiteral("f3_rotate"), 3, tr("회전 삼각"), tr("반지름 15 m 삼각 대형이 제자리에서 두 바퀴 회전"), QStringLiteral("formation"), true},
        {QStringLiteral("f3_morph"), 3, tr("대형 변환 (일렬 → 삼각 → 종대)"), tr("가로 일렬 → 삼각형 → 세로 일렬 → 가로 일렬로 바뀌며, 바뀔 때마다 2초 정지"), QStringLiteral("formation"), true},
        {QStringLiteral("f3_bloom"), 3, tr("꽃 피우기 (3대)"), tr("120° 간격으로 돌며 반지름 10 m ↔ 30 m로 두 번 피었다 오므림"), QStringLiteral("formation"), true},
        {QStringLiteral("f3_v_line"), 3, tr("V자 편대 왕복"), tr("V자 대형으로 70 m 전진, 방향을 뒤집어 V자로 복귀"), QStringLiteral("formation"), true},
        {QStringLiteral("f4_diamond_square"), 4, tr("다이아몬드 편대 사각 이동"), tr("다이아몬드 대형을 유지한 채 한 변 50 m 사각형을 이동"), QStringLiteral("formation"), true},
        {QStringLiteral("f4_rotate"), 4, tr("회전 사각"), tr("반지름 14 m 사각 대형이 제자리에서 두 바퀴 회전"), QStringLiteral("formation"), true},
        {QStringLiteral("f4_morph"), 4, tr("대형 변환 (일렬 → 사각 → 다이아몬드)"), tr("가로 일렬 → 사각형 → 다이아몬드 → 사각형 → 가로 일렬, 바뀔 때마다 2초 정지"), QStringLiteral("formation"), true},
        {QStringLiteral("f4_bloom"), 4, tr("꽃 피우기 (4대)"), tr("90° 간격으로 돌며 반지름 10 m ↔ 32 m로 두 번 피었다 오므림"), QStringLiteral("formation"), true},
        {QStringLiteral("f4_v_line"), 4, tr("V자 편대 왕복 (4대)"), tr("4대 V자 대형으로 70 m 전진, 방향을 뒤집어 복귀"), QStringLiteral("formation"), true},
        {QStringLiteral("f4_cross_spin"), 4, tr("엇갈려 도는 두 쌍"), tr("안쪽 두 대(반지름 10 m)와 바깥 두 대(26 m)가 서로 반대 방향으로 두 바퀴"), QStringLiteral("formation"), true},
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

    if (id.startsWith(QLatin1String("f"))) return _frames(id, s);
    if (id == QLatin1String("t1_spiral")) {
        Path p;
        for (int i = 0; i <= 24; i++) {
            const double a = qDegreesToRadians(720.0 * i / 24);
            p << wp(20 * s * qSin(a), 20 * s * qCos(a), 0, 8.0 * i / 24);
        }
        return {p};
    }
    if (id == QLatin1String("t1_heart")) {
        Path p;
        for (int i = 0; i <= 24; i++) {
            const double t = 2 * M_PI * i / 24;
            const double x = 16 * qPow(qSin(t), 3), y = 13 * qCos(t) - 5 * qCos(2 * t) - 2 * qCos(3 * t) - qCos(4 * t);
            p << wp(1.6 * x * s, (1.6 * y + 10) * s);
        }
        return {p};
    }
    if (id == QLatin1String("t1_lemni")) {
        Path p;
        for (int i = 0; i <= 24; i++) {
            const double t = 2 * M_PI * i / 24 + M_PI / 2;
            const double d = 1 + qSin(t) * qSin(t);
            p << wp(30 * qCos(t) / d * s, 30 * qSin(t) * qCos(t) / d * s);
        }
        return {p};
    }
    if (id == QLatin1String("t1_rose")) {
        Path p;
        for (int i = 0; i <= 48; i++) {
            const double th = 2 * M_PI * i / 48;
            const double r = 25 * qCos(2 * th);
            p << wp(r * qSin(th) * s, r * qCos(th) * s);
        }
        return {p};
    }
    if (id == QLatin1String("t1_slalom")) {
        Path p;
        for (int i = 0; i <= 8; i++) p << wp((i % 2 ? 10 : -10) * s, (-40 + 10 * i) * s);
        p << wp(0, 40 * s, 2) << wp(0, -40 * s);
        return {p};
    }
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

QList<MLMissionTemplates::Path> MLMissionTemplates::_frames(const QString &id, double s) const
{
    // keyframes: frame k of every vehicle is reached at the same time
    auto P = [s](double x, double y) { Wp w; w.x = x * s; w.y = y * s; return w; };
    auto route = [&](const QList<QPair<double, double>> &centres, const QList<QPair<double, double>> &offsets) {
        QList<Path> r;
        for (const auto &o : offsets) {
            Path p;
            for (const auto &c : centres) p << P(c.first + o.first, c.second + o.second);
            r << p;
        }
        return r;
    };
    // rotating ring: radius(u), angle(u) for u in 0..1, phase per vehicle (deg), direction per vehicle
    auto ring = [&](int steps, const std::function<double(double)> &radius, const std::function<double(double)> &angle,
                    const QList<double> &phases, const QList<int> &dirs, const std::function<QPair<double, double>(double)> &centre) {
        QList<Path> r;
        for (int i = 0; i < phases.size(); i++) {
            Path p;
            for (int k = 0; k <= steps; k++) {
                const double u = double(k) / steps;
                const double a = qDegreesToRadians(phases[i]) + dirs[i] * angle(u);
                const auto c = centre(u);
                p << P(c.first + radius(u) * qSin(a), c.second + radius(u) * qCos(a));
            }
            r << p;
        }
        return r;
    };
    auto fixed = [](double) { return qMakePair(0.0, 0.0); };
    auto breathe = [](double r0, double r1, int times) { return [=](double u) { return r0 + (r1 - r0) * (0.5 - 0.5 * qCos(2 * M_PI * times * u)); }; };
    auto turns = [](double n) { return [=](double u) { return 2 * M_PI * n * u; }; };
    auto constant = [](double r) { return [=](double) { return r; }; };
    const QList<QPair<double, double>> sq40 = {{-20, -20}, {-20, 20}, {20, 20}, {20, -20}, {-20, -20}};
    const QList<QPair<double, double>> sq50 = {{-25, -25}, {-25, 25}, {25, 25}, {25, -25}, {-25, -25}};

    if (id == QLatin1String("f2_square")) return route(sq40, {{-5, 0}, {5, 0}});
    if (id == QLatin1String("f2_orbit_move")) {
        return ring(32, constant(8), turns(2), {0, 180}, {1, 1}, [](double u) { return qMakePair(0.0, -30 + 60 * (u < 0.5 ? 2 * u : 2 - 2 * u)); });
    }
    if (id == QLatin1String("f2_heart")) {
        Path a, b;
        for (int k = 0; k <= 16; k++) {
            const double t = M_PI * k / 16;
            const double x = 1.6 * 16 * qPow(qSin(t), 3), y = 1.6 * (13 * qCos(t) - 5 * qCos(2 * t) - 2 * qCos(3 * t) - qCos(4 * t)) + 10;
            a << P(x + 3, y);
            b << P(-x - 3, y);
        }
        return {a, b};
    }
    if (id == QLatin1String("f2_helix")) return ring(32, breathe(15, 30, 2), turns(2), {0, 180}, {1, 1}, fixed);
    if (id == QLatin1String("f2_mirror")) {
        Path a, b;
        for (int k = 0; k <= 24; k++) {
            const double t = M_PI - 4 * M_PI * k / 24;       // start at the outer point, two laps
            a << P(-18 + 12 * qCos(t), 12 * qSin(t));
            b << P(18 - 12 * qCos(t), 12 * qSin(t));
        }
        return {a, b};
    }
    if (id == QLatin1String("f3_tri_square")) return route(sq50, {{0, 8}, {-7, -4}, {7, -4}});
    if (id == QLatin1String("f3_rotate")) return ring(48, constant(15), turns(2), {0, 120, 240}, {1, 1, 1}, fixed);
    if (id == QLatin1String("f3_morph")) {
        // per vehicle: line abreast → triangle → column → line through the middle → line abreast (each held 2 s)
        const QList<QList<QPair<double, double>>> f = {
            {{-15, -20}, {-15, -20}, {-12, -6}, {-12, -6}, {0, -15}, {0, -15}, {-15, 0}, {-15, 0}, {-15, -20}},
            {{0, -20}, {0, -20}, {0, 12}, {0, 12}, {0, 15}, {0, 15}, {0, 0}, {0, 0}, {0, -20}},
            {{15, -20}, {15, -20}, {12, -6}, {12, -6}, {0, 0}, {0, 0}, {15, 0}, {15, 0}, {15, -20}},
        };
        QList<Path> r;
        for (const auto &v : f) { Path p; for (const auto &q : v) p << P(q.first, q.second); r << p; }
        return r;
    }
    if (id == QLatin1String("f3_bloom")) return ring(36, breathe(10, 30, 2), turns(1), {0, 120, 240}, {1, 1, 1}, fixed);
    if (id == QLatin1String("f3_v_line") || id == QLatin1String("f4_v_line")) {
        const bool four = id == QLatin1String("f4_v_line");
        const QList<QPair<double, double>> fwd = four ? QList<QPair<double, double>>{{-6, -6}, {6, -6}, {-12, -12}, {12, -12}}
                                                      : QList<QPair<double, double>>{{0, 0}, {-8, -8}, {8, -8}};
        QList<Path> r;
        for (const auto &o : fwd) {
            Path p;
            p << P(o.first, -35 + o.second) << P(o.first, 35 + o.second) << P(o.first, 35 + o.second)
              << P(o.first, 35 - o.second) << P(o.first, -35 - o.second) << P(o.first, -35 - o.second);
            r << p;
        }
        return r;
    }
    if (id == QLatin1String("f4_diamond_square")) return route(sq50, {{0, 10}, {10, 0}, {0, -10}, {-10, 0}});
    if (id == QLatin1String("f4_rotate")) return ring(48, constant(14), turns(2), {0, 90, 180, 270}, {1, 1, 1, 1}, fixed);
    if (id == QLatin1String("f4_morph")) {
        const QList<QList<QPair<double, double>>> f = {
            {{-22.5, -20}, {-22.5, -20}, {-10, -10}, {-10, -10}, {0, -14}, {0, -14}, {-10, -10}, {-10, -10}, {-22.5, -20}},
            {{-7.5, -20}, {-7.5, -20}, {-10, 10}, {-10, 10}, {-14, 0}, {-14, 0}, {-10, 10}, {-10, 10}, {-7.5, -20}},
            {{7.5, -20}, {7.5, -20}, {10, 10}, {10, 10}, {0, 14}, {0, 14}, {10, 10}, {10, 10}, {7.5, -20}},
            {{22.5, -20}, {22.5, -20}, {10, -10}, {10, -10}, {14, 0}, {14, 0}, {10, -10}, {10, -10}, {22.5, -20}},
        };
        QList<Path> r;
        for (const auto &v : f) { Path p; for (const auto &q : v) p << P(q.first, q.second); r << p; }
        return r;
    }
    if (id == QLatin1String("f4_bloom")) return ring(36, breathe(10, 32, 2), turns(1), {0, 90, 180, 270}, {1, 1, 1, 1}, fixed);
    if (id == QLatin1String("f4_cross_spin")) {
        QList<Path> in = ring(48, constant(10), turns(2), {0, 180}, {1, 1}, fixed);
        QList<Path> out = ring(48, constant(26), turns(2), {90, 270}, {-1, -1}, fixed);
        return {in[0], out[0], in[1], out[1]};
    }
    return {};
}

QVariantList MLMissionTemplates::templates(int n) const
{
    QVariantList r;
    for (const Tpl &t : _all()) {
        if (t.n == n) {
            r.append(QVariantMap{{QStringLiteral("id"), t.id}, {QStringLiteral("n"), t.n}, {QStringLiteral("title"), t.title}, {QStringLiteral("desc"), t.desc},
                                 {QStringLiteral("kind"), t.kind}, {QStringLiteral("timed"), t.timed}});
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

    // v1.3.23 보기 전용: with fewer vehicles connected, a template can still be previewed on stand-in launch points
    // (6 m apart, east-west, at originLat/originLon). Such a plan is never sent (send() refuses "virtual").
    const bool virt = params.value(QStringLiteral("virtual")).toBool();
    QList<int> ids;
    if (virt) {
        for (int i = 1; i <= tpl->n; i++) ids << i;
    } else {
        for (const QVariant &v : sysids) ids << v.toInt();
    }
    std::sort(ids.begin(), ids.end());
    if (ids.size() != tpl->n) {
        p.errors << tr("이 미션은 기체 %1대용입니다 (선택 %2대)").arg(tpl->n).arg(ids.size());
        return p;
    }
    // where each vehicle is now (its launch point)
    struct Pos { int id; double lat, lon; };
    QList<Pos> pos;
    if (virt) {
        double oLat = params.value(QStringLiteral("originLat"), 0.0).toDouble();
        double oLon = params.value(QStringLiteral("originLon"), 0.0).toDouble();
        if (oLat == 0.0 && oLon == 0.0) { oLat = 37.0; oLon = 127.0; }
        for (int i = 0; i < ids.size(); i++) {
            const double east = (i - (ids.size() - 1) / 2.0) * 6.0;
            pos << Pos{ids[i], oLat, oLon + east / (111320.0 * qCos(qDegreesToRadians(oLat)))};
        }
        p.notes << tr("보기 전용 — 가상의 이륙 지점(6 m 간격)으로 그린 경로입니다. 기체 %1대가 연결되면 보낼 수 있습니다").arg(tpl->n);
    }
    for (int sid : (virt ? QList<int>() : ids)) {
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
    if (best.size() != ids.size()) {      // v1.3.37 a position that is not a number (no home): refuse, never index an empty list
        p.errors << tr("경로 위치를 계산하지 못했습니다 — 홈 위치(GPS)를 확인하세요");
        return p;
    }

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
    // formation: every leg takes the same time for every vehicle — the slowest leg sets it (fastest vehicle at the chosen
    // speed), each vehicle gets its own speed for that leg; a vehicle with (almost) no way to go waits there. They wait
    // at the first keyframe so that all leave it together (the one with the longest way there waits least).
    QList<double> legT;
    if (tpl->timed && !p.v.isEmpty()) {
        p.timed = true;
        const int K = p.v.first().path.size();
        legT = QList<double>(K, 0.0);
        for (int k = 1; k < K; k++) {
            double m = 0;
            for (const Plan::V &v : p.v) m = qMax(m, qHypot(v.path[k].x - v.path[k - 1].x, v.path[k].y - v.path[k - 1].y));
            legT[k] = qMax(2.0, m / speed);
            p.formationSeconds += legT[k];
        }
        double maxReach = 0;
        for (const Plan::V &v : p.v) {
            maxReach = qMax(maxReach, v.alt / kClimb + qHypot(v.path[0].x - v.hx, v.path[0].y - v.hy) / speed);
        }
        p.seconds = 0;
        for (int i = 0; i < p.v.size(); i++) {
            Plan::V &v = p.v[i];
            // each waits at its start point until the operator releases all together ([편대 출발]); without it they
            // leave one by one after kSyncHold (still on their own altitude layers)
            v.path[0].hold = kSyncHold;
            for (int k = 1; k < K; k++) {
                Wp &w = v.path[k];
                const double d = qHypot(w.x - v.path[k - 1].x, w.y - v.path[k - 1].y);
                if (d < 0.3) {
                    w.speed = 0;
                    w.hold += legT[k];
                } else if (d / legT[k] < 0.5) {
                    w.speed = 0.5;
                    w.hold += legT[k] - d / 0.5;
                } else {
                    w.speed = d / legT[k];
                }
            }
            const Wp &last = v.path.last();
            v.seconds = maxReach + 10.0 + p.formationSeconds + qHypot(v.hx - last.x, v.hy - last.y) / speed + v.alt / kSink + 0.5 * K;
            p.seconds = qMax(p.seconds, v.seconds);
        }
        p.notes << tr("편대 비행 %1초 — 기체별 속도를 구간마다 맞춰 대형을 유지합니다 (최고 %2 m/s)")
                       .arg(qRound(p.formationSeconds)).arg(speed, 0, 'f', 0);
        p.notes << tr("시작 위치에 모두 모이면 [편대 출발] — 누르지 않으면 2분 뒤 각자 출발(고도 층으로 분리)");
        p.notes << tr("바람·가감속 차이로 대형이 몇 m 어긋날 수 있음");
    }

    // checks
    if (maxAlt > kSiteAltLimit) {
        p.warnings << tr("최고 고도 %1 m — 시험장 고도 기준(25 m 이하)을 확인하세요").arg(maxAlt, 0, 'f', 0);
    }
    if (baseAlt < 8.0) {     // v1.3.37 5 m option: a low pass is allowed, the operator checks what stands around
        p.warnings << tr("기준 고도 %1 m — 낮은 고도입니다. 나무·전선·건물 등 주변 장애물 높이를 확인하세요").arg(baseAlt, 0, 'f', 0);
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
            auto pathMin = [&](const QList<QPair<double, double>> &l1, const QList<QPair<double, double>> &l2, bool transitOnly) {
                for (int i = 0; i + 1 < l1.size(); i++) {
                    if (transitOnly && i != 0 && i != l1.size() - 2) continue;      // launch point → start, end → launch point
                    for (int j = 0; j + 1 < l2.size(); j++) {
                        if (transitOnly && j != 0 && j != l2.size() - 2) continue;  // formation legs are checked by time below
                        dmin = qMin(dmin, segSeg(l1[i].first, l1[i].second, l1[i + 1].first, l1[i + 1].second, l2[j].first, l2[j].second, l2[j + 1].first, l2[j + 1].second));
                    }
                }
            };
            if (!p.timed) {
                pathMin(la, lb, false);
            } else {
                // formation: the paths overlap by design; what counts is where both are at the same moment
                pathMin(la, lb, true);
                double tmin = 1e18;
                for (int k = 1; k < A.path.size() && k < legT.size(); k++) {
                    for (int q = 0; q <= 10; q++) {
                        const double u = q / 10.0;
                        const double ax = A.path[k - 1].x + u * (A.path[k].x - A.path[k - 1].x), ay = A.path[k - 1].y + u * (A.path[k].y - A.path[k - 1].y);
                        const double bx = B.path[k - 1].x + u * (B.path[k].x - B.path[k - 1].x), by = B.path[k - 1].y + u * (B.path[k].y - B.path[k - 1].y);
                        tmin = qMin(tmin, qHypot(ax - bx, ay - by));
                    }
                }
                const double tdz = qAbs(A.alt - B.alt);
                if (tmin < 3.0 && tdz < 3.0) {
                    p.errors << tr("편대 비행 중 UAV %1·%2가 같은 시각에 수평 %3 m, 고도 차 %4 m까지 붙습니다").arg(A.sysid, 2, 10, QLatin1Char('0')).arg(B.sysid, 2, 10, QLatin1Char('0')).arg(tmin, 0, 'f', 0).arg(tdz, 0, 'f', 0);
                } else if (tmin < kNearM) {
                    p.warnings << tr("편대 비행 중 UAV %1·%2 같은 시각 최소 수평 %3 m — 고도 %4 m 차로 분리").arg(A.sysid, 2, 10, QLatin1Char('0')).arg(B.sysid, 2, 10, QLatin1Char('0')).arg(tmin, 0, 'f', 0).arg(tdz, 0, 'f', 0);
                } else {
                    p.notes << tr("편대 비행 중 UAV %1·%2 같은 시각 최소 수평 간격 %3 m").arg(A.sysid, 2, 10, QLatin1Char('0')).arg(B.sysid, 2, 10, QLatin1Char('0')).arg(tmin, 0, 'f', 0);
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
            // (formation: only the legs to and from the formation — during it every vehicle is up at its layer)
            auto overHome = [&](const QList<QPair<double, double>> &l, const Plan::V &O) {
                double d = 1e18;
                for (int i = 0; i + 1 < l.size(); i++) {
                    if (p.timed ? (i != 0 && i != l.size() - 2) : (i == 0 || i == l.size() - 2)) continue;
                    d = qMin(d, segDist(l[i].first, l[i].second, l[i + 1].first, l[i + 1].second, O.hx, O.hy));
                }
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
        Vehicle *veh = virt ? nullptr : _vehicle(v.sysid);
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
        int speeds = 0;
        for (const Wp &w : v.path) if (w.speed > 0) speeds++;
        vs.append(QVariantMap{{QStringLiteral("sysid"), v.sysid}, {QStringLiteral("layer"), v.layer}, {QStringLiteral("alt"), v.alt},
                              {QStringLiteral("path"), path}, {QStringLiteral("home"), en(v.hx, v.hy)},
                              {QStringLiteral("lengthM"), qRound(v.length)}, {QStringLiteral("seconds"), qRound(v.seconds)},
                              {QStringLiteral("items"), v.path.size() + 4 + speeds + (speeds ? 1 : 0)}});
    }
    return QVariantMap{{QStringLiteral("ok"), p.ok}, {QStringLiteral("errors"), p.errors}, {QStringLiteral("warnings"), p.warnings},
                       {QStringLiteral("notes"), p.notes}, {QStringLiteral("timed"), p.timed}, {QStringLiteral("virtual"), params.value(QStringLiteral("virtual")).toBool()}, {QStringLiteral("formationSeconds"), qRound(p.formationSeconds)},
                       {QStringLiteral("vehicles"), vs}, {QStringLiteral("seconds"), qRound(p.seconds)}, {QStringLiteral("extent"), qRound(p.extent)},
                       {QStringLiteral("center"), QVariantMap{{QStringLiteral("lat"), p.lat0}, {QStringLiteral("lon"), p.lon0}}}};
}

QVariantMap MLMissionTemplates::loadToPlan(QObject *missionController, const QString &id, const QVariantMap &params, double homeLat, double homeLon)
{
    auto fail = [](const QStringList &e) { return QVariantMap{{QStringLiteral("ok"), false}, {QStringLiteral("errors"), e}}; };
    auto *mc = qobject_cast<MissionController *>(missionController);
    if (!mc) return fail({tr("미션 계획을 열 수 없습니다")});
    if (!qIsFinite(homeLat) || !qIsFinite(homeLon) || (homeLat == 0.0 && homeLon == 0.0)) {
        qCWarning(MLMissionTplLog).noquote() << "MLPLANTPL refused: no home" << homeLat << homeLon;
        return fail({tr("홈 위치가 없어 넣을 수 없습니다 — 지도에서 홈 위치를 정하세요")});
    }
    QVariantMap pp = params;
    pp.insert(QStringLiteral("virtual"), true);       // one stand-in launch point exactly at the planned home
    pp.insert(QStringLiteral("originLat"), homeLat);
    pp.insert(QStringLiteral("originLon"), homeLon);
    const Plan p = _plan(id, pp, {});
    if (p.v.size() != 1) return fail(p.errors.isEmpty() ? QStringList{tr("미션 계획 창에는 1대용 예시만 넣을 수 있습니다")} : p.errors);
    // only the geometric checks matter here (no vehicle state): keep errors that are about the path
    if (!p.errors.isEmpty()) return fail(p.errors);
    const Plan::V &v = p.v.first();
    const double heading = params.value(QStringLiteral("heading"), 0.0).toDouble();
    const double speed = qBound(1.0, params.value(QStringLiteral("speed"), 3.0).toDouble(), 10.0);
    const QGeoCoordinate home(v.hlat, v.hlon);
    int idx = mc->visualItems() ? mc->visualItems()->count() : 1;
    int added = 0;
    if (auto *t = qobject_cast<SimpleMissionItem *>(mc->insertTakeoffItem(home, idx++))) {
        t->altitude()->setRawValue(v.alt);
        added++;
    }
    bool first = true;
    for (const Wp &w : v.path) {
        double la = 0, lo = 0;
        _toLatLon(p, w.x, w.y, heading, &la, &lo);
        auto *it = qobject_cast<SimpleMissionItem *>(mc->insertSimpleMissionItem(QGeoCoordinate(la, lo), idx++));
        if (!it) continue;
        it->altitude()->setRawValue(v.alt + w.dz);
        if (w.hold > 0) it->missionItem().setParam1(w.hold);
        if (first && it->speedSection()) {
            auto *ss = qobject_cast<SpeedSection *>(it->speedSection());
            if (ss) { ss->setSpecifyFlightSpeed(true); ss->flightSpeed()->setRawValue(speed); }
        }
        first = false;
        added++;
    }
    if (auto *above = qobject_cast<SimpleMissionItem *>(mc->insertSimpleMissionItem(home, idx++))) {
        above->altitude()->setRawValue(v.alt);
        added++;
    }
    if (mc->insertLandItem(home, idx++)) added++;
    qCInfo(MLMissionTplLog).noquote() << "MLPLANTPL" << id << added << "items";
    return QVariantMap{{QStringLiteral("ok"), true}, {QStringLiteral("count"), added}, {QStringLiteral("warnings"), p.warnings}};
}

namespace {
// the plan items [전체 이동] moves: points with a position that are not takeoff / land / return and not at home
bool movableItem(SimpleMissionItem *s, const QGeoCoordinate &home)
{
    if (!s || !s->specifiesCoordinate()) return false;
    switch (s->mavCommand()) {
    case MAV_CMD_NAV_TAKEOFF: case MAV_CMD_NAV_VTOL_TAKEOFF: case MAV_CMD_NAV_LAND: case MAV_CMD_NAV_VTOL_LAND:
    case MAV_CMD_NAV_RETURN_TO_LAUNCH:
        return false;
    default: break;
    }
    const QGeoCoordinate c = s->coordinate();
    if (home.isValid() && c.isValid() && QGeoCoordinate(c.latitude(), c.longitude()).distanceTo(QGeoCoordinate(home.latitude(), home.longitude())) < 1.0) return false;
    return c.isValid();
}
}

QVariantMap MLMissionTemplates::planMovable(QObject *missionController) const
{
    QVariantMap r{{QStringLiteral("count"), 0}, {QStringLiteral("skipped"), 0}};
    auto *mc = qobject_cast<MissionController *>(missionController);
    if (!mc || !mc->visualItems()) return r;
    const QGeoCoordinate home = mc->plannedHomePosition();
    int n = 0, skipped = 0;
    double la = 0, lo = 0, sig = 0;
    for (int i = 1; i < mc->visualItems()->count(); i++) {        // 0 = planned home
        QObject *o = mc->visualItems()->get(i);
        if (qobject_cast<ComplexMissionItem *>(o)) { skipped++; continue; }
        auto *s = qobject_cast<SimpleMissionItem *>(o);
        if (!movableItem(s, home)) continue;
        la += s->coordinate().latitude(); lo += s->coordinate().longitude(); n++;
        sig += (s->coordinate().latitude() * 1.7 + s->coordinate().longitude() * 3.1) * (i + 1);
    }
    r.insert(QStringLiteral("sig"), sig);      // changes when any of these points moves (undo, editing)
    r.insert(QStringLiteral("count"), n);
    r.insert(QStringLiteral("skipped"), skipped);
    if (n) { r.insert(QStringLiteral("lat"), la / n); r.insert(QStringLiteral("lon"), lo / n); }
    return r;
}

int MLMissionTemplates::planTranslate(QObject *missionController, double distance, double azimuth)
{
    auto *mc = qobject_cast<MissionController *>(missionController);
    if (!mc || !mc->visualItems() || !(distance > 0.0) || distance > 5000.0) return 0;
    const QGeoCoordinate home = mc->plannedHomePosition();
    QList<SimpleMissionItem *> items;      // decide first, then move (a moved point must not change the choice)
    for (int i = 1; i < mc->visualItems()->count(); i++) {
        auto *s = qobject_cast<SimpleMissionItem *>(mc->visualItems()->get(i));
        if (movableItem(s, home)) items << s;
    }
    for (SimpleMissionItem *s : items) {
        const QGeoCoordinate c = s->coordinate();
        QGeoCoordinate m = c.atDistanceAndAzimuth(distance, azimuth);
        m.setAltitude(c.altitude());
        s->setCoordinate(m);
    }
    return items.size();
}

int MLMissionTemplates::planRotate(QObject *missionController, double lat, double lon, double deg)
{
    auto *mc = qobject_cast<MissionController *>(missionController);
    const QGeoCoordinate centre(lat, lon);
    if (!mc || !mc->visualItems() || !centre.isValid() || !qIsFinite(deg) || qAbs(deg) < 1e-6 || qAbs(deg) > 360.0) return 0;
    const QGeoCoordinate home = mc->plannedHomePosition();
    QList<SimpleMissionItem *> items;
    for (int i = 1; i < mc->visualItems()->count(); i++) {
        auto *s = qobject_cast<SimpleMissionItem *>(mc->visualItems()->get(i));
        if (movableItem(s, home)) items << s;
    }
    for (SimpleMissionItem *s : items) {
        const QGeoCoordinate c = s->coordinate();
        const QGeoCoordinate flat(c.latitude(), c.longitude());
        const double d = centre.distanceTo(flat);
        if (d < 0.01) continue;
        QGeoCoordinate m = centre.atDistanceAndAzimuth(d, centre.azimuthTo(flat) + deg);
        m.setAltitude(c.altitude());
        s->setCoordinate(m);
    }
    return items.size();
}

bool MLMissionTemplates::send(const QString &id, const QVariantMap &params, const QVariantList &sysids)
{
    if (!_busy.isEmpty()) return false;
    if (params.value(QStringLiteral("virtual")).toBool()) {     // a 보기 전용 preview is never flown
        qCWarning(MLMissionTplLog).noquote() << "MLMISSION refused" << id << "preview only (virtual launch points)";
        return false;
    }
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
    _start.clear();
    _formationIds.clear();
    if (_sending.timed) _formationIds = queue;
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
    bool speedChanged = false;
    for (const Wp &w : pv->path) {
        double lat, lon;
        _toLatLon(_sending, w.x, w.y, _sendHeading, &lat, &lon);
        if (w.speed > 0) {      // formation: this vehicle's speed for the leg into this keyframe
            items << new MissionItem(seq++, MAV_CMD_DO_CHANGE_SPEED, MAV_FRAME_MISSION, 1, w.speed, -1, 0, 0, 0, 0, true, false);
            speedChanged = true;
        }
        if (_sending.timed && &w == &pv->path.first()) {    // the start waypoint itself (after any speed item)
            _start.insert(sid, Start{seq, lat, lon, pv->alt + w.dz});
        }
        items << new MissionItem(seq++, MAV_CMD_NAV_WAYPOINT, MAV_FRAME_GLOBAL_RELATIVE_ALT, w.hold, 0, 0, qQNaN(), lat, lon, pv->alt + w.dz, true, false);
    }
    if (speedChanged) {         // back to the chosen speed for the way home
        items << new MissionItem(seq++, MAV_CMD_DO_CHANGE_SPEED, MAV_FRAME_MISSION, 1, _sendSpeed, -1, 0, 0, 0, 0, true, false);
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

QVariantMap MLMissionTemplates::formationState() const
{
    QVariantList vs;
    bool ready = !_formationIds.isEmpty();
    for (int sid : _formationIds) {
        Vehicle *v = _vehicle(sid);
        QString st = QStringLiteral("missing");
        double dist = -1;
        if (v && _start.contains(sid) && holdsSent(sid)) {
            const Start &s0 = _start.value(sid);
            // MissionManager::currentIndex() is the vehicle's own MISSION_CURRENT seq; PX4 keeps no home item, so it
            // is one less than our list index (setCurrentMissionSequence() converts back the same way)
            const int cur = v->missionManager()->currentIndex() + (v->firmwarePlugin()->sendHomePositionToVehicle() ? 0 : 1);
            const QGeoCoordinate here = v->coordinate();
            dist = here.isValid() ? here.distanceTo(QGeoCoordinate(s0.lat, s0.lon)) : -1;
            const double alt = v->altitudeRelative()->rawValue().toDouble();
            if (!v->flying()) st = QStringLiteral("ground");
            else if (cur > s0.seq) st = QStringLiteral("gone");
            else if (cur == s0.seq && dist >= 0 && dist < 3.0 && qAbs(alt - s0.alt) < 2.0 && !v->vehicleLinkManager()->communicationLost()) st = QStringLiteral("waiting");
            else st = QStringLiteral("moving");
        }
        if (st != QLatin1String("waiting")) ready = false;
        QVariantMap row{{QStringLiteral("sysid"), sid}, {QStringLiteral("state"), st}, {QStringLiteral("dist"), dist}};
        if (v && _start.contains(sid)) {    // what the check looked at, for the log and the test
            row.insert(QStringLiteral("cur"), v->missionManager()->currentIndex() + (v->firmwarePlugin()->sendHomePositionToVehicle() ? 0 : 1));
            row.insert(QStringLiteral("startSeq"), _start.value(sid).seq);
            row.insert(QStringLiteral("dAlt"), v->altitudeRelative()->rawValue().toDouble() - _start.value(sid).alt);
        }
        vs.append(row);
    }
    return QVariantMap{{QStringLiteral("active"), !_formationIds.isEmpty()}, {QStringLiteral("ready"), ready}, {QStringLiteral("vehicles"), vs}};
}

bool MLMissionTemplates::formationGo()
{
    if (!formationState().value(QStringLiteral("ready")).toBool()) {
        qCWarning(MLMissionTplLog).noquote() << "MLFORMATION go refused - not all waiting at their start";
        return false;
    }
    // one after another in the same event-loop turn: the commands leave within milliseconds
    for (int sid : _formationIds) {
        if (Vehicle *v = _vehicle(sid)) v->setCurrentMissionSequence(_start.value(sid).seq + 1);
    }
    qCWarning(MLMissionTplLog).noquote() << "MLFORMATION go" << _lastTemplate << _formationIds.size() << "vehicles";
    return true;
}

void MLMissionTemplates::clearSent()
{
    _sent.clear();
    _sentCount.clear();
    _start.clear();
    _formationIds.clear();
    emit changed();
}

bool MLMissionTemplates::holdsSent(int sysid) const
{
    Vehicle *v = _vehicle(sysid);
    return v && _sentCount.contains(sysid) && v->missionManager()->missionItems().size() == _sentCount.value(sysid);
}
