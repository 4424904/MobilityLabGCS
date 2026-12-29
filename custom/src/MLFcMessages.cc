#include "MLFcMessages.h"

#include "MultiVehicleManager.h"
#include "Vehicle.h"

#include <QtCore/QDateTime>
#include <QtCore/QRegularExpression>

namespace {
// Known flight-controller messages → plain Korean. Order matters: the first match wins.
// \1 \2 … in the Korean text are the captured parts (numbers, names). Unknown messages stay as they came.
struct Rule {
    const char *re;
    const char *ko;
};
const Rule kRules[] = {
    // v1.3.42 PX4 sensor calibration ("[cal] …")
    {R"(^calibration started:\s*\d+\s+mag\b)", "나침반 보정 시작"},
    {R"(^calibration done:\s*mag\b)", "나침반 보정 완료"},
    {R"(^calibration started:\s*\d+\s+gyro\b)", "자이로 보정 시작"},
    {R"(^calibration done:\s*gyro\b)", "자이로 보정 완료"},
    {R"(^calibration started:\s*\d+\s+accel\b)", "가속도계 보정 시작"},
    {R"(^calibration done:\s*accel\b)", "가속도계 보정 완료"},
    {R"(^calibration started:\s*\d+\s+level\b)", "수평 보정 시작"},
    {R"(^calibration done:\s*level\b)", "수평 보정 완료"},
    {R"(^calibration started:\s*\d+\s+airspeed\b)", "대기속도 보정 시작"},
    {R"(^calibration done:\s*airspeed\b)", "대기속도 보정 완료"},
    {R"(^down orientation detected)", "방향 감지: 바로 놓은 방향"},
    {R"(^down side done, rotate to a different side)", "바로 놓은 방향 완료 — 다른 방향으로 놓으세요"},
    {R"(^down side already completed)", "바로 놓은 방향은(는) 이미 끝난 방향입니다"},
    {R"(^hold still, measuring down side)", "바로 놓은 방향 측정 중 — 움직이지 마세요"},
    {R"(^down side calibration: progress <(\d+)>)", "바로 놓은 방향 측정 · 전체 \\1%"},
    {R"(^up orientation detected)", "방향 감지: 뒤집은 방향"},
    {R"(^up side done, rotate to a different side)", "뒤집은 방향 완료 — 다른 방향으로 놓으세요"},
    {R"(^up side already completed)", "뒤집은 방향은(는) 이미 끝난 방향입니다"},
    {R"(^hold still, measuring up side)", "뒤집은 방향 측정 중 — 움직이지 마세요"},
    {R"(^up side calibration: progress <(\d+)>)", "뒤집은 방향 측정 · 전체 \\1%"},
    {R"(^left orientation detected)", "방향 감지: 왼쪽 면 아래"},
    {R"(^left side done, rotate to a different side)", "왼쪽 면 아래 완료 — 다른 방향으로 놓으세요"},
    {R"(^left side already completed)", "왼쪽 면 아래은(는) 이미 끝난 방향입니다"},
    {R"(^hold still, measuring left side)", "왼쪽 면 아래 측정 중 — 움직이지 마세요"},
    {R"(^left side calibration: progress <(\d+)>)", "왼쪽 면 아래 측정 · 전체 \\1%"},
    {R"(^right orientation detected)", "방향 감지: 오른쪽 면 아래"},
    {R"(^right side done, rotate to a different side)", "오른쪽 면 아래 완료 — 다른 방향으로 놓으세요"},
    {R"(^right side already completed)", "오른쪽 면 아래은(는) 이미 끝난 방향입니다"},
    {R"(^hold still, measuring right side)", "오른쪽 면 아래 측정 중 — 움직이지 마세요"},
    {R"(^right side calibration: progress <(\d+)>)", "오른쪽 면 아래 측정 · 전체 \\1%"},
    {R"(^front orientation detected)", "방향 감지: 기수 아래"},
    {R"(^front side done, rotate to a different side)", "기수 아래 완료 — 다른 방향으로 놓으세요"},
    {R"(^front side already completed)", "기수 아래은(는) 이미 끝난 방향입니다"},
    {R"(^hold still, measuring front side)", "기수 아래 측정 중 — 움직이지 마세요"},
    {R"(^front side calibration: progress <(\d+)>)", "기수 아래 측정 · 전체 \\1%"},
    {R"(^back orientation detected)", "방향 감지: 꼬리 아래"},
    {R"(^back side done, rotate to a different side)", "꼬리 아래 완료 — 다른 방향으로 놓으세요"},
    {R"(^back side already completed)", "꼬리 아래은(는) 이미 끝난 방향입니다"},
    {R"(^hold still, measuring back side)", "꼬리 아래 측정 중 — 움직이지 마세요"},
    {R"(^back side calibration: progress <(\d+)>)", "꼬리 아래 측정 · 전체 \\1%"},
    {R"(^progress <(\d+)>)", "보정 진행 \\1%"},
    {R"(^calibration failed:?\s*(.*)$)", "보정 실패: \\1"},
    {R"(^calibration cancelled)", "보정 취소됨"},
    {R"(^ensure sensor is not measuring wind)", "센서가 바람을 받지 않게 하세요"},
    {R"(^(blow into front of pitot|create air ?flow).*)", "센서 앞쪽으로 바람을 불어 주세요"},
    {R"(^calibration done:\s*(.*)$)", "보정 완료: \\1"},
    // arming / preflight (PX4)
    {R"(^preflight fail:?\s*(.*)$)", "이륙 전 점검 실패: \\1"},
    {R"(^arming denied:?\s*(.*)$)", "시동 거부: \\1"},
    {R"(^disarmed by auto preflight disarming)", "이륙하지 않아 자동으로 시동 꺼짐"},
    {R"(^disarmed by landing)", "착륙해서 시동 꺼짐"},
    {R"(^armed by external command)", "외부 명령으로 시동 걸림"},
    {R"(^disarmed by external command)", "외부 명령으로 시동 꺼짐"},
    {R"(^armed by rc)", "조종기로 시동 걸림"},
    {R"(^disarmed by rc)", "조종기로 시동 꺼짐"},
    {R"(^ready for takeoff!?)", "이륙 준비 완료"},
    {R"(^takeoff detected)", "이륙 감지"},
    {R"(^landing detected)", "착륙 감지"},
    {R"(^landed)", "착륙함"},
    // sensors
    {R"(compass sensor (\d+) missing)", "자기계(나침반) \\1번이 보이지 않음"},
    {R"(compass (\d+ )?uncalibrated|mag (\d+ )?uncalibrated|compass not calibrated)", "자기계(나침반) 보정 필요"},
    {R"(compasses? (\d+ )?inconsistent|mag(netometer)?s? inconsistent)", "자기계 값이 서로 다름 — 금속·전선 근처인지 확인, 보정 필요"},
    {R"(accel(erometer)? (\d+ )?uncalibrated|accel not calibrated)", "가속도계 보정 필요"},
    {R"(gyro (\d+ )?uncalibrated|gyro not calibrated)", "자이로 보정 필요"},
    {R"(accel(erometer)?s? inconsistent)", "가속도계 값이 서로 다름 — 보정 필요"},
    {R"(gyros? inconsistent)", "자이로 값이 서로 다름 — 보정 필요"},
    {R"(baro(meter)? (sensor )?(\d+ )?missing|no valid baro)", "기압계가 보이지 않음"},
    {R"(airspeed sensor)", "대기속도 센서 확인 필요"},
    {R"(high accelerometer bias|accel bias)", "가속도계 편차 큼 — 기체를 평평하게 두고 다시 시도"},
    {R"(high gyro bias|gyro bias)", "자이로 편차 큼 — 기체를 움직이지 말고 다시 시도"},
    // GPS / estimator
    {R"(gps (fix )?too low|no gps fix|gps fix lost)", "GPS 고정 안 됨"},
    {R"(gps (hdop|pdop|epv|eph) too high)", "GPS 정밀도 낮음 — 하늘이 트인 곳에서 기다리기"},
    {R"(gps (vertical|horizontal) (speed|position) (drift )?too high)", "GPS 위치가 흔들림 — 기다리기"},
    {R"(not enough satellites|too few satellites|sats too low)", "GPS 위성 수 부족"},
    {R"(ekf.*(not ready|initializing)|estimator not ready|ekf still aligning)", "위치 추정기 준비 중 — 잠시 기다리기"},
    {R"(ekf.*(failure|unhealthy)|estimator (failure|unhealthy))", "위치 추정기 이상"},
    {R"(home position (set|updated))", "홈 위치 설정됨"},
    // RC / link / battery
    {R"(no rc|rc not found|manual control lost|rc lost|radio failsafe|rc failsafe)", "조종기 신호 없음"},
    {R"(rc calibration|rc not calibrated)", "조종기 보정 필요"},
    {R"(data link lost|gcs connection lost|connection to ground station lost)", "지상국(GCS) 링크 끊김"},
    {R"(data link regained|gcs connection regained|connection to ground station regained)", "지상국(GCS) 링크 복구"},
    {R"(low battery|battery low)", "배터리 부족"},
    {R"(critical battery|battery critical)", "배터리 위험 수준"},
    {R"(dangerously low battery|battery emergency)", "배터리 비상 — 즉시 착륙"},
    {R"(battery (unhealthy|fault))", "배터리 이상"},
    // modes / mission / failsafe
    {R"(failsafe (enabled|activated):?\s*(.*))", "페일세이프 동작: \\2"},
    {R"(failsafe (disabled|deactivated|cleared))", "페일세이프 해제"},
    {R"(returning to (launch|home)|return mode|rtl)", "복귀(RTL) 중"},
    {R"(mission finished|mission complete)", "미션 완료"},
    {R"(mission started|executing mission)", "미션 시작"},
    {R"(mission (is )?invalid|mission rejected)", "미션이 올바르지 않음 — 계획 확인"},
    {R"(reached (mission )?(item|waypoint) #?(\d+))", "경유점 \\3 도착"},
    {R"(geofence (violation|breach|violated))", "지오펜스 벗어남"},
    {R"(switching to mode ['"]?([^'"]+)['"]? is currently not possible|mode not available)", "지금은 그 비행 모드로 바꿀 수 없음"},
    {R"(takeoff altitude|takeoff too low)", "이륙 고도 확인 필요"},
    {R"(high wind|wind too high)", "바람이 강함"},
    {R"(crash detected|attitude failure)", "자세 이상(추락 감지)"},
    {R"(parachute)", "낙하산 관련 메시지"},
    {R"(vibration|high vibration)", "진동이 큼 — 프로펠러·장착 확인"},
    {R"(cpu load too high|high cpu load)", "비행제어기 부하 높음"},
    {R"(sd card|logging)", "기록(SD 카드) 관련 메시지"},
};

struct Compiled {
    QRegularExpression re;
    QString ko;
};
const QList<Compiled> &rules()
{
    static const QList<Compiled> r = [] {
        QList<Compiled> out;
        for (const Rule &x : kRules) {
            out.append({QRegularExpression(QString::fromUtf8(x.re), QRegularExpression::CaseInsensitiveOption), QString::fromUtf8(x.ko)});
        }
        return out;
    }();
    return r;
}
} // namespace

MLFcMessages::MLFcMessages(QObject *parent)
    : QObject(parent)
{
    if (MultiVehicleManager *mvm = MultiVehicleManager::instance()) {
        connect(mvm, &MultiVehicleManager::vehicleAdded, this, &MLFcMessages::_add);
    }
}

void MLFcMessages::_add(Vehicle *v)
{
    if (!v) {
        return;
    }
    const int id = v->id();
    connect(v, &Vehicle::textMessageReceived, this, [this, id](int, int, int severity, QString text, QString) {
        text = text.trimmed();
        if (text.isEmpty()) {
            return;
        }
        // PX4 prefixes like "[cmd] " / "[px4] " are not for the operator
        static const QRegularExpression prefix(QStringLiteral(R"(^\[[^\]]{1,16}\]\s*)"));
        QString shown = text;
        shown.remove(prefix);
        QList<Msg> &l = _msgs[id];
        l.append({QDateTime::currentMSecsSinceEpoch(), severity, text, ko(shown)});
        if (l.size() > 200) {
            const int drop = l.size() - 200;
            l.erase(l.begin(), l.begin() + drop);
            _read[id] = qMax(0, _read.value(id) - drop);
        }
        emit changed(id);
    });
}

QString MLFcMessages::ko(const QString &text) const
{
    for (const Compiled &c : rules()) {
        const QRegularExpressionMatch m = c.re.match(text);
        if (!m.hasMatch()) {
            continue;
        }
        QString out = c.ko;
        for (int i = 1; i <= m.lastCapturedIndex() && i <= 9; i++) {
            out.replace(QStringLiteral("\\%1").arg(i), m.captured(i).trimmed());
        }
        // a translated "reason" part (preflight fail: <reason>) is itself translated when known
        const int colon = out.indexOf(QStringLiteral(": "));
        if (colon > 0 && colon + 2 < out.size()) {
            const QString rest = out.mid(colon + 2);
            const QString restKo = ko(rest);
            if (restKo != rest) {
                out = out.left(colon + 2) + restKo;
            }
        }
        return out.trimmed().endsWith(QLatin1Char(':')) ? out.trimmed().chopped(1) : out.trimmed();
    }
    return text;
}

QVariantList MLFcMessages::messages(int sysid, int max) const
{
    QVariantList out;
    const QList<Msg> l = _msgs.value(sysid);
    for (int i = l.size() - 1; i >= 0 && out.size() < max; i--) {
        const Msg &m = l.at(i);
        out.append(QVariantMap{
            {QStringLiteral("time"), QDateTime::fromMSecsSinceEpoch(m.ms).toString(QStringLiteral("HH:mm:ss"))},
            {QStringLiteral("sev"), m.sev},
            {QStringLiteral("level"), m.sev <= 3 ? QStringLiteral("error") : (m.sev == 4 ? QStringLiteral("warning") : QStringLiteral("info"))},
            {QStringLiteral("text"), m.ko},
            {QStringLiteral("orig"), m.orig},
            {QStringLiteral("translated"), m.ko != m.orig},
        });
    }
    return out;
}

int MLFcMessages::unread(int sysid) const
{
    return qMax(0, int(_msgs.value(sysid).size()) - _read.value(sysid));
}

int MLFcMessages::unreadProblems(int sysid) const
{
    const QList<Msg> l = _msgs.value(sysid);
    int n = 0;
    for (int i = _read.value(sysid); i < l.size(); i++) {
        if (l.at(i).sev <= 4) {
            n++;
        }
    }
    return n;
}

void MLFcMessages::markRead(int sysid)
{
    _read[sysid] = int(_msgs.value(sysid).size());
    emit changed(sysid);
}

void MLFcMessages::clear(int sysid)
{
    _msgs.remove(sysid);
    _read.remove(sysid);
    emit changed(sysid);
}
