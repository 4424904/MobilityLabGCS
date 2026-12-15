// MobilityLab GCS — flight-controller log analysis (v1.3.13). See MLFcLog.h.
#include "MLFcLog.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDateTime>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QRegularExpression>
#include <QtCore/QSet>
#include <QtCore/QTimeZone>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <functional>
#include <limits>

namespace {

QString tr(const char *s)
{
    return QCoreApplication::translate("MLFcLog", s);
}

template <typename T>
T rd(const uchar *p)
{
    T v;
    std::memcpy(&v, p, sizeof(T));
    return v;
}

// ---------------------------------------------------------------------------------------------
// ULog
// ---------------------------------------------------------------------------------------------
struct UField {
    QString name;
    char kind = 0;   // 'b' int8 'B' uint8 'h' 'H' 'i' 'I' 'q' 'Q' 'f' 'd' '?' bool 'c' char
    int off = 0;
    int bytes = 0;
};

int primSize(const QString &t, char *kind)
{
    static const QHash<QString, QPair<int, char>> m = {
        {QStringLiteral("int8_t"), {1, 'b'}},   {QStringLiteral("uint8_t"), {1, 'B'}},
        {QStringLiteral("int16_t"), {2, 'h'}},  {QStringLiteral("uint16_t"), {2, 'H'}},
        {QStringLiteral("int32_t"), {4, 'i'}},  {QStringLiteral("uint32_t"), {4, 'I'}},
        {QStringLiteral("int64_t"), {8, 'q'}},  {QStringLiteral("uint64_t"), {8, 'Q'}},
        {QStringLiteral("float"), {4, 'f'}},    {QStringLiteral("double"), {8, 'd'}},
        {QStringLiteral("bool"), {1, '?'}},     {QStringLiteral("char"), {1, 'c'}},
    };
    const auto it = m.constFind(t);
    if (it == m.constEnd()) {
        return 0;
    }
    *kind = it->second;
    return it->first;
}

double val(const uchar *p, char kind)
{
    switch (kind) {
    case 'b': return rd<qint8>(p);
    case 'B': case '?': case 'c': return rd<quint8>(p);
    case 'h': return rd<qint16>(p);
    case 'H': return rd<quint16>(p);
    case 'i': return rd<qint32>(p);
    case 'I': return rd<quint32>(p);
    case 'q': return double(rd<qint64>(p));
    case 'Q': return double(rd<quint64>(p));
    case 'f': return rd<float>(p);
    case 'd': return rd<double>(p);
    default: return std::numeric_limits<double>::quiet_NaN();
    }
}

// flattens a format into primitive fields with byte offsets; returns the size, -1 on an unknown type
int flatten(const QHash<QString, QString> &formats, const QString &name, const QString &prefix, int base,
            QVector<UField> &out, int depth = 0)
{
    if (depth > 8 || !formats.contains(name)) {
        return -1;
    }
    int off = base;
    const QStringList parts = formats.value(name).split(QLatin1Char(';'), Qt::SkipEmptyParts);
    for (const QString &part : parts) {
        const int sp = part.lastIndexOf(QLatin1Char(' '));
        if (sp <= 0) {
            continue;
        }
        QString type = part.left(sp).trimmed();
        const QString fname = part.mid(sp + 1).trimmed();
        int count = 1;
        bool isArray = false;
        const int lb = type.indexOf(QLatin1Char('['));
        if (lb > 0) {
            count = type.mid(lb + 1, type.indexOf(QLatin1Char(']')) - lb - 1).toInt();
            type = type.left(lb);
            isArray = true;
        }
        char kind = 0;
        const int ps = primSize(type, &kind);
        for (int i = 0; i < count; i++) {
            const QString fn = prefix + fname + (isArray ? QStringLiteral("[%1]").arg(i) : QString());
            if (ps > 0) {
                if (!fname.startsWith(QLatin1String("_padding")) && !(kind == 'c' && isArray)) {
                    out.append(UField{fn, kind, off, ps});
                }
                off += ps;
            } else {
                const int sz = flatten(formats, type, fn + QLatin1Char('.'), off, out, depth + 1);
                if (sz < 0) {
                    return -1;
                }
                off += sz;
            }
        }
    }
    return off - base;
}

// topics and fields the analysis uses (everything else is skipped while parsing)
const QHash<QString, QStringList> &ulogWanted()
{
    static const QHash<QString, QStringList> w = {
        {QStringLiteral("vehicle_status"), {QStringLiteral("arming_state"), QStringLiteral("nav_state"), QStringLiteral("failsafe"), QStringLiteral("vehicle_type"), QStringLiteral("is_rotary_wing")}},
        {QStringLiteral("vehicle_land_detected"), {QStringLiteral("landed")}},
        {QStringLiteral("vehicle_imu_status"), {QStringLiteral("accel_vibration_metric"), QStringLiteral("gyro_vibration_metric"),
                                                QStringLiteral("accel_clipping[0]"), QStringLiteral("accel_clipping[1]"), QStringLiteral("accel_clipping[2]")}},
        {QStringLiteral("sensor_combined"), {QStringLiteral("accelerometer_m_s2[0]"), QStringLiteral("accelerometer_m_s2[1]"), QStringLiteral("accelerometer_m_s2[2]")}},
        {QStringLiteral("actuator_motors"), {QStringLiteral("control[0]"), QStringLiteral("control[1]"), QStringLiteral("control[2]"), QStringLiteral("control[3]"),
                                             QStringLiteral("control[4]"), QStringLiteral("control[5]"), QStringLiteral("control[6]"), QStringLiteral("control[7]")}},
        {QStringLiteral("actuator_outputs"), {QStringLiteral("noutputs"), QStringLiteral("output[0]"), QStringLiteral("output[1]"), QStringLiteral("output[2]"), QStringLiteral("output[3]"),
                                              QStringLiteral("output[4]"), QStringLiteral("output[5]"), QStringLiteral("output[6]"), QStringLiteral("output[7]")}},
        {QStringLiteral("battery_status"), {QStringLiteral("voltage_v"), QStringLiteral("voltage_filtered_v"), QStringLiteral("current_a"), QStringLiteral("discharged_mah"), QStringLiteral("remaining")}},
        {QStringLiteral("sensor_gps"), {QStringLiteral("satellites_used"), QStringLiteral("eph"), QStringLiteral("hdop"), QStringLiteral("fix_type"), QStringLiteral("time_utc_usec")}},
        {QStringLiteral("vehicle_gps_position"), {QStringLiteral("satellites_used"), QStringLiteral("eph"), QStringLiteral("hdop"), QStringLiteral("fix_type"), QStringLiteral("time_utc_usec")}},
        {QStringLiteral("estimator_status"), {QStringLiteral("vel_test_ratio"), QStringLiteral("pos_test_ratio"), QStringLiteral("hgt_test_ratio"), QStringLiteral("mag_test_ratio")}},
        {QStringLiteral("vehicle_local_position"), {QStringLiteral("z")}},
        {QStringLiteral("cpuload"), {QStringLiteral("load")}},
        {QStringLiteral("input_rc"), {QStringLiteral("rc_lost"), QStringLiteral("rssi")}},
    };
    return w;
}

struct USub {
    QString topic;
    int multi = 0;
    QVector<UField> fields;   // wanted fields only (timestamp first)
    int size = 0;
    bool wanted = false;
};

QString cleanText(QByteArray b)
{
    // drop ANSI colour codes and trailing tabs/NULs the firmware leaves in its messages
    QString s = QString::fromUtf8(b).trimmed();
    static const QRegularExpression ansi(QStringLiteral("\x1b\\[[0-9;]*m"));
    s.remove(ansi);
    s.remove(QChar(0));
    return s.trimmed();
}

// ---------------------------------------------------------------------------------------------
// statistics helpers
// ---------------------------------------------------------------------------------------------
struct Window {
    QVector<QPair<double, double>> spans;   // [t0, t1)
    bool contains(double t) const
    {
        for (const auto &s : spans) {
            if (t >= s.first && t < s.second) {
                return true;
            }
        }
        return false;
    }
    double total() const
    {
        double d = 0;
        for (const auto &s : spans) {
            d += s.second - s.first;
        }
        return d;
    }
};

Window spansWhere(const MLFcLog::Series *s, const std::function<bool(double)> &on, double end)
{
    Window w;
    if (!s || s->t.isEmpty()) {
        return w;
    }
    double start = -1;
    for (int i = 0; i < s->t.size(); i++) {
        const bool o = on(s->v[i]);
        if (o && start < 0) {
            start = s->t[i];
        } else if (!o && start >= 0) {
            w.spans.append({start, s->t[i]});
            start = -1;
        }
    }
    if (start >= 0) {
        w.spans.append({start, std::max(end, start)});
    }
    return w;
}

struct Stat {
    double min = std::numeric_limits<double>::quiet_NaN();
    double max = std::numeric_limits<double>::quiet_NaN();
    double mean = std::numeric_limits<double>::quiet_NaN();
    int n = 0;
};

Stat statOf(const MLFcLog::Series *s, const Window *w = nullptr, bool skipZero = false)
{
    Stat r;
    if (!s) {
        return r;
    }
    double sum = 0;
    for (int i = 0; i < s->t.size(); i++) {
        const double v = s->v[i];
        if (!std::isfinite(v) || (skipZero && v == 0) || (w && !w->spans.isEmpty() && !w->contains(s->t[i]))) {
            continue;
        }
        if (r.n == 0 || v < r.min) r.min = v;
        if (r.n == 0 || v > r.max) r.max = v;
        sum += v;
        r.n++;
    }
    if (r.n) {
        r.mean = sum / r.n;
    }
    return r;
}

QString f1(double v, int d = 1)
{
    return std::isfinite(v) ? QString::number(v, 'f', d) : QStringLiteral("—");
}

// downsamples a series to at most n points for charts: [[t, v], …]
QVariantList chartOf(const MLFcLog::Series *s, int n = 400, double scale = 1.0)
{
    QVariantList out;
    if (!s || s->t.isEmpty()) {
        return out;
    }
    const int step = std::max(1, int(s->t.size() / n));
    for (int i = 0; i < s->t.size(); i += step) {
        // keep the largest value of each bucket, so peaks survive
        double vmax = s->v[i];
        for (int j = i; j < std::min<int>(s->t.size(), i + step); j++) {
            if (std::isfinite(s->v[j]) && (!std::isfinite(vmax) || s->v[j] > vmax)) {
                vmax = s->v[j];
            }
        }
        if (std::isfinite(vmax)) {
            out.append(QVariant(QVariantList{s->t[i], vmax * scale}));
        }
    }
    return out;
}

} // namespace

// =============================================================================================
// parsing
// =============================================================================================
bool MLFcLog::parseULog(const uchar *d, qint64 n)
{
    format = QStringLiteral("ulog");
    static const uchar magic[7] = {0x55, 0x4c, 0x6f, 0x67, 0x01, 0x12, 0x35};
    if (n < 16 || std::memcmp(d, magic, 7) != 0) {
        error = tr("ULog 파일이 아닙니다");
        return false;
    }
    const quint64 t0 = rd<quint64>(d + 8);
    QHash<QString, QString> formats;   // name → "type field;…"
    QHash<int, USub> subs;             // msg_id → subscription
    QVector<qint64> appended;
    quint64 lastTs = t0;
    QString swRelease;
    QString swGit;

    auto tOf = [t0](quint64 ts) { return ts >= t0 ? double(ts - t0) / 1e6 : 0.0; };
    static const uchar sync[8] = {0x2F, 0x73, 0x13, 0x20, 0x25, 0x0C, 0xBB, 0x12};

    qint64 pos = 16;
    while (pos + 3 <= n) {
        qint64 limit = n;
        while (!appended.isEmpty() && appended.first() <= pos) {
            appended.removeFirst();
        }
        if (!appended.isEmpty()) {
            limit = appended.first();
        }
        const int size = rd<quint16>(d + pos);
        const char type = char(d[pos + 2]);
        const uchar *m = d + pos + 3;
        if (pos + 3 + size > limit) {
            if (limit < n) {
                pos = limit;   // the rest of this segment was cut by the logger; continue in the appended data
                continue;
            }
            break;   // truncated file: keep what was read
        }
        static const QByteArray known("BFIMPQADRLCSO");
        if (!known.contains(type)) {
            // corruption: look for the next sync marker
            const QByteArray hay = QByteArray::fromRawData(reinterpret_cast<const char *>(d + pos + 1), int(std::min<qint64>(limit - pos - 1, 1 << 30)));
            const int at = hay.indexOf(QByteArray::fromRawData(reinterpret_cast<const char *>(sync), 8));
            if (at < 0) {
                break;
            }
            pos = pos + 1 + at;
            continue;
        }
        switch (type) {
        case 'B':
            if (size >= 40 && (m[8] & 0x1)) {
                for (int i = 0; i < 3; i++) {
                    const quint64 off = rd<quint64>(m + 16 + 8 * i);
                    if (off > 0 && qint64(off) < n) {
                        appended.append(qint64(off));
                    }
                }
                std::sort(appended.begin(), appended.end());
            }
            break;
        case 'F': {
            const QString s = QString::fromLatin1(reinterpret_cast<const char *>(m), size);
            const int c = s.indexOf(QLatin1Char(':'));
            if (c > 0) {
                formats.insert(s.left(c), s.mid(c + 1));
            }
            break;
        }
        case 'I': {
            const int kl = m[0];
            if (1 + kl > size) break;
            const QString key = QString::fromLatin1(reinterpret_cast<const char *>(m + 1), kl);
            const uchar *v = m + 1 + kl;
            const int vl = size - 1 - kl;
            const QString name = key.section(QLatin1Char(' '), 1);
            if (key.startsWith(QLatin1String("char"))) {
                const QString sv = QString::fromLatin1(reinterpret_cast<const char *>(v), vl).remove(QChar(0)).trimmed();
                if (name == QLatin1String("ver_hw")) board = sv;
                else if (name == QLatin1String("ver_sw")) swGit = sv.left(8);
                else if (name == QLatin1String("sys_name") && firmware.isEmpty()) firmware = sv;
            } else if (name == QLatin1String("ver_sw_release") && vl >= 4) {
                const quint32 r = rd<quint32>(v);
                swRelease = QStringLiteral("%1.%2.%3").arg((r >> 24) & 0xff).arg((r >> 16) & 0xff).arg((r >> 8) & 0xff);
            }
            break;
        }
        case 'P': {
            const int kl = m[0];
            if (1 + kl + 4 > size) break;
            const QString key = QString::fromLatin1(reinterpret_cast<const char *>(m + 1), kl);
            const QString name = key.section(QLatin1Char(' '), 1);
            const uchar *v = m + 1 + kl;
            if (!params.contains(name)) {
                params.insert(name, key.startsWith(QLatin1String("float")) ? double(rd<float>(v)) : double(rd<qint32>(v)));
            }
            break;
        }
        case 'A': {
            if (size < 4) break;
            const int multi = m[0];
            const int id = rd<quint16>(m + 1);
            const QString topic = QString::fromLatin1(reinterpret_cast<const char *>(m + 3), size - 3);
            USub s;
            s.topic = topic;
            s.multi = multi;
            const auto &want = ulogWanted();
            if (want.contains(topic) && formats.contains(topic)) {
                QVector<UField> all;
                s.size = flatten(formats, topic, QString(), 0, all);
                const QStringList &wf = want.value(topic);
                for (const UField &f : all) {
                    if (f.name == QLatin1String("timestamp") || wf.contains(f.name)) {
                        s.fields.append(f);
                    }
                }
                s.wanted = s.size > 0 && !s.fields.isEmpty() && s.fields.first().name == QLatin1String("timestamp");
            }
            subs.insert(id, s);
            break;
        }
        case 'D': {
            if (size < 2) break;
            const int id = rd<quint16>(m);
            const auto it = subs.constFind(id);
            if (it == subs.constEnd()) break;
            const quint64 tsPeek = size >= 10 ? rd<quint64>(m + 2) : 0;
            if (tsPeek > lastTs) lastTs = tsPeek;
            // the logger drops trailing padding, so a message can be shorter than its format: check each field
            if (!it->wanted || size - 2 < it->fields.first().off + 8) break;
            const int avail = size - 2;
            const uchar *p = m + 2;
            const quint64 ts = rd<quint64>(p + it->fields.first().off);
            const double t = tOf(ts);
            const QString pre = it->multi > 0 ? QStringLiteral("%1#%2.").arg(it->topic).arg(it->multi) : it->topic + QLatin1Char('.');
            for (int i = 1; i < it->fields.size(); i++) {
                const UField &f = it->fields[i];
                if (f.off + f.bytes > avail) continue;
                Series &s = series[pre + f.name];
                s.t.append(t);
                s.v.append(val(p + f.off, f.kind));
            }
            break;
        }
        case 'L':
        case 'C': {
            const int hdr = type == 'L' ? 9 : 11;
            if (size < hdr) break;
            const int lvl = m[0] >= '0' && m[0] <= '7' ? m[0] - '0' : 6;
            const quint64 ts = rd<quint64>(m + (type == 'L' ? 1 : 3));
            const QString text = cleanText(QByteArray(reinterpret_cast<const char *>(m + hdr), size - hdr));
            if (!text.isEmpty()) {
                messages.append(QVariantMap{{QStringLiteral("t"), tOf(ts)}, {QStringLiteral("level"), lvl}, {QStringLiteral("text"), text}});
            }
            break;
        }
        default:
            break;
        }
        pos += 3 + size;
    }
    duration = tOf(lastTs);
    if (firmware.isEmpty()) firmware = QStringLiteral("PX4");
    if (!swRelease.isEmpty() && swRelease != QLatin1String("0.0.0")) firmware += QLatin1Char(' ') + swRelease;
    else if (!swGit.isEmpty()) firmware += QLatin1Char(' ') + swGit;

    // UTC start: first GNSS sample with a UTC time
    for (const QString &g : {QStringLiteral("sensor_gps"), QStringLiteral("vehicle_gps_position")}) {
        const Series *u = _s(g + QStringLiteral(".time_utc_usec"));
        if (!u) continue;
        for (int i = 0; i < u->t.size(); i++) {
            if (u->v[i] > 1.5e15) {   // after 2017
                startUtcUs = qint64(u->v[i]) - qint64(u->t[i] * 1e6);
                break;
            }
        }
        if (startUtcUs) break;
    }
    return true;
}

bool MLFcLog::parseDataFlash(const uchar *d, qint64 n)
{
    format = QStringLiteral("dataflash");
    struct Fmt {
        int len = 0;
        QString name;
        QByteArray fmt;
        QStringList labels;
        QVector<int> off;
        int timeIdx = -1;
        double timeScale = 1e-6;
        int instIdx = -1;
    };
    QHash<int, Fmt> fmts;
    static const QHash<QString, QStringList> want = {
        {QStringLiteral("VIBE"), {QStringLiteral("VibeX"), QStringLiteral("VibeY"), QStringLiteral("VibeZ"), QStringLiteral("Clip0"), QStringLiteral("Clip1"), QStringLiteral("Clip2"), QStringLiteral("Clip")}},
        {QStringLiteral("BAT"), {QStringLiteral("Volt"), QStringLiteral("Curr"), QStringLiteral("CurrTot"), QStringLiteral("RemPct")}},
        {QStringLiteral("RCOU"), {QStringLiteral("C1"), QStringLiteral("C2"), QStringLiteral("C3"), QStringLiteral("C4"), QStringLiteral("C5"), QStringLiteral("C6"), QStringLiteral("C7"), QStringLiteral("C8")}},
        {QStringLiteral("GPS"), {QStringLiteral("NSats"), QStringLiteral("HDop"), QStringLiteral("Status"), QStringLiteral("GWk"), QStringLiteral("GMS")}},
        {QStringLiteral("CTUN"), {QStringLiteral("Alt")}},
        {QStringLiteral("MODE"), {QStringLiteral("ModeNum"), QStringLiteral("Mode")}},
        {QStringLiteral("ARM"), {QStringLiteral("ArmState")}},
        {QStringLiteral("PM"), {QStringLiteral("Load")}},
        {QStringLiteral("XKF4"), {QStringLiteral("SV"), QStringLiteral("SP"), QStringLiteral("SH"), QStringLiteral("SM")}},
        {QStringLiteral("NKF4"), {QStringLiteral("SV"), QStringLiteral("SP"), QStringLiteral("SH"), QStringLiteral("SM")}},
        {QStringLiteral("EV"), {QStringLiteral("Id")}},
        {QStringLiteral("ERR"), {QStringLiteral("Subsys"), QStringLiteral("ECode")}},
    };
    auto sizeOf = [](char c) -> int {
        switch (c) {
        case 'b': case 'B': case 'M': return 1;
        case 'h': case 'H': case 'c': case 'C': return 2;
        case 'i': case 'I': case 'f': case 'e': case 'E': case 'L': case 'n': return 4;
        case 'd': case 'q': case 'Q': return 8;
        case 'N': return 16;
        case 'Z': case 'a': return 64;
        default: return -1;
        }
    };
    auto num = [](const uchar *p, char c) -> double {
        switch (c) {
        case 'b': return rd<qint8>(p);
        case 'B': case 'M': return rd<quint8>(p);
        case 'h': return rd<qint16>(p);
        case 'H': return rd<quint16>(p);
        case 'c': return rd<qint16>(p) * 0.01;
        case 'C': return rd<quint16>(p) * 0.01;
        case 'i': return rd<qint32>(p);
        case 'I': return rd<quint32>(p);
        case 'e': return rd<qint32>(p) * 0.01;
        case 'E': return rd<quint32>(p) * 0.01;
        case 'L': return rd<qint32>(p) * 1e-7;
        case 'f': return rd<float>(p);
        case 'd': return rd<double>(p);
        case 'q': return double(rd<qint64>(p));
        case 'Q': return double(rd<quint64>(p));
        default: return std::numeric_limits<double>::quiet_NaN();
        }
    };
    auto str = [](const uchar *p, int len) {
        return QString::fromLatin1(reinterpret_cast<const char *>(p), len).remove(QChar(0)).trimmed();
    };

    double tFirst = -1;
    double tLast = 0;
    qint64 pos = 0;
    int bad = 0;
    while (pos + 3 <= n) {
        if (d[pos] != 0xA3 || d[pos + 1] != 0x95) {
            pos++;
            if (++bad > (1 << 20) && fmts.isEmpty()) {
                break;
            }
            continue;
        }
        const int type = d[pos + 2];
        const uchar *m = d + pos + 3;
        if (type == 128) {
            if (pos + 89 > n) break;
            Fmt f;
            const int t = m[0];
            f.len = m[1];
            f.name = str(m + 2, 4);
            f.fmt = QByteArray(reinterpret_cast<const char *>(m + 6), 16);
            f.fmt.truncate(int(std::strlen(f.fmt.constData())));
            f.labels = str(m + 22, 64).split(QLatin1Char(','));
            int off = 0;
            bool ok = true;
            for (char c : f.fmt) {
                const int s = sizeOf(c);
                if (s < 0) { ok = false; break; }
                f.off.append(off);
                off += s;
            }
            if (ok && off + 3 == f.len) {
                for (int i = 0; i < f.labels.size() && i < f.fmt.size(); i++) {
                    if (f.labels[i] == QLatin1String("TimeUS")) { f.timeIdx = i; f.timeScale = 1e-6; }
                    else if (f.labels[i] == QLatin1String("TimeMS") && f.timeIdx < 0) { f.timeIdx = i; f.timeScale = 1e-3; }
                    else if (f.labels[i] == QLatin1String("Instance") || f.labels[i] == QLatin1String("Inst") ||
                             (f.labels[i] == QLatin1String("I") && f.name == QLatin1String("GPS")) ||
                             (f.labels[i] == QLatin1String("IMU") && f.name == QLatin1String("VIBE"))) {
                        f.instIdx = i;
                    }
                }
                fmts.insert(t, f);
            }
            pos += 89;
            continue;
        }
        const auto it = fmts.constFind(type);
        if (it == fmts.constEnd() || pos + it->len > n) {
            pos++;
            continue;
        }
        const Fmt &f = *it;
        double t = std::numeric_limits<double>::quiet_NaN();
        if (f.timeIdx >= 0) {
            const double raw = num(m + f.off[f.timeIdx], f.fmt[f.timeIdx]) * f.timeScale;
            if (tFirst < 0 && raw > 0) tFirst = raw;
            t = tFirst >= 0 ? raw - tFirst : 0;
            if (t > tLast) tLast = t;
        }
        if (f.name == QLatin1String("PARM")) {
            const int ni = f.labels.indexOf(QStringLiteral("Name"));
            const int vi = f.labels.indexOf(QStringLiteral("Value"));
            if (ni >= 0 && vi >= 0 && f.fmt[ni] == 'N') {
                const QString pn = str(m + f.off[ni], 16);
                if (!params.contains(pn)) params.insert(pn, num(m + f.off[vi], f.fmt[vi]));
            }
        } else if (f.name == QLatin1String("MSG")) {
            const int mi = f.labels.indexOf(QStringLiteral("Message"));
            if (mi >= 0 && f.fmt[mi] == 'Z') {
                const QString text = str(m + f.off[mi], 64);
                if (firmware.isEmpty() && QRegularExpression(QStringLiteral("^(ArduCopter|ArduPlane|ArduRover|ArduSub|ArduHeli|Rover|Blimp|AntennaTracker)\\b")).match(text).hasMatch()) {
                    firmware = text.section(QLatin1Char('('), 0, 0).trimmed();
                }
                if (!text.isEmpty()) messages.append(QVariantMap{{QStringLiteral("t"), std::isfinite(t) ? t : 0.0}, {QStringLiteral("level"), 6}, {QStringLiteral("text"), text}});
            }
        } else if (want.contains(f.name) && std::isfinite(t)) {
            const QStringList &wf = want.value(f.name);
            int inst = 0;
            if (f.instIdx >= 0) inst = int(num(m + f.off[f.instIdx], f.fmt[f.instIdx]));
            const QString pre = inst > 0 ? QStringLiteral("%1#%2.").arg(f.name).arg(inst) : f.name + QLatin1Char('.');
            for (int i = 0; i < f.labels.size() && i < f.fmt.size(); i++) {
                if (!wf.contains(f.labels[i])) continue;
                const char c = f.fmt[i];
                if (c == 'n' || c == 'N' || c == 'Z' || c == 'a') continue;
                Series &s = series[pre + f.labels[i]];
                s.t.append(t);
                s.v.append(num(m + f.off[i], c));
            }
        }
        pos += f.len;
    }
    if (fmts.isEmpty()) {
        error = tr("ArduPilot 로그(.bin) 형식을 읽지 못했습니다");
        return false;
    }
    duration = tLast;
    if (firmware.isEmpty()) firmware = QStringLiteral("ArduPilot");

    // ERR → messages (subsystem names from ArduPilot's LogErrorSubsystem)
    static const QHash<int, QString> sub = {
        {1, QStringLiteral("MAIN")}, {2, QStringLiteral("RADIO")}, {3, QStringLiteral("COMPASS")}, {5, QStringLiteral("FAILSAFE_RADIO")},
        {6, QStringLiteral("FAILSAFE_BATT")}, {7, QStringLiteral("FAILSAFE_GPS")}, {8, QStringLiteral("FAILSAFE_GCS")}, {9, QStringLiteral("FAILSAFE_FENCE")},
        {10, QStringLiteral("FLIGHT_MODE")}, {11, QStringLiteral("GPS")}, {12, QStringLiteral("CRASH_CHECK")}, {16, QStringLiteral("EKFCHECK")},
        {17, QStringLiteral("FAILSAFE_EKFINAV")}, {18, QStringLiteral("BARO")}, {19, QStringLiteral("CPU")}, {24, QStringLiteral("EKF_PRIMARY")},
        {25, QStringLiteral("THRUST_LOSS_CHECK")}, {26, QStringLiteral("FAILSAFE_SENSORS")}, {29, QStringLiteral("FAILSAFE_VIBE")}, {30, QStringLiteral("INTERNAL_ERROR")},
    };
    const Series *es = _s(QStringLiteral("ERR.Subsys"));
    const Series *ec = _s(QStringLiteral("ERR.ECode"));
    if (es && ec) {
        for (int i = 0; i < es->t.size() && i < ec->t.size(); i++) {
            const int s = int(es->v[i]);
            const int c = int(ec->v[i]);
            messages.append(QVariantMap{{QStringLiteral("t"), es->t[i]}, {QStringLiteral("level"), c == 0 ? 6 : 3},
                                        {QStringLiteral("text"), QStringLiteral("ERR %1 (%2) code %3%4").arg(sub.value(s, QStringLiteral("SUBSYS"))).arg(s).arg(c)
                                                                     .arg(c == 0 ? QStringLiteral(" — 해제") : QString())}});
        }
    }
    std::sort(messages.begin(), messages.end(), [](const QVariant &a, const QVariant &b) {
        return a.toMap().value(QStringLiteral("t")).toDouble() < b.toMap().value(QStringLiteral("t")).toDouble();
    });

    // UTC start from GPS week / ms
    const Series *wk = _s(QStringLiteral("GPS.GWk"));
    const Series *ms = _s(QStringLiteral("GPS.GMS"));
    if (wk && ms) {
        for (int i = 0; i < wk->t.size() && i < ms->t.size(); i++) {
            if (wk->v[i] > 1000) {
                // GPS epoch 1980-01-06, 18 leap seconds since 2017
                const qint64 gpsMs = qint64(wk->v[i]) * 604800000LL + qint64(ms->v[i]);
                const qint64 unixUs = (gpsMs + 315964800000LL - 18000LL) * 1000LL;
                startUtcUs = unixUs - qint64(wk->t[i] * 1e6);
                break;
            }
        }
    }
    return true;
}

const MLFcLog::Series *MLFcLog::_s(const QString &key) const
{
    const auto it = series.constFind(key);
    return it == series.constEnd() || it->t.isEmpty() ? nullptr : &*it;
}

const MLFcLog::Series *MLFcLog::_first(const QStringList &keys) const
{
    for (const QString &k : keys) {
        if (const Series *s = _s(k)) {
            return s;
        }
    }
    return nullptr;
}

// =============================================================================================
// analysis
// =============================================================================================
QVariantMap MLFcLog::report(const QString &path, qint64 size) const
{
    const bool px4 = format == QLatin1String("ulog");
    QVariantMap metrics;
    QVariantList findings;
    QVariantMap charts;
    auto add = [&findings](int level, const QString &title, const QString &detail, const QString &action) {
        findings.append(QVariantMap{{QStringLiteral("level"), level}, {QStringLiteral("title"), title},
                                    {QStringLiteral("detail"), detail}, {QStringLiteral("action"), action}});
    };

    // ---- armed / airborne windows -----------------------------------------------------------
    Window armed;
    Window air;
    if (px4) {
        armed = spansWhere(_s(QStringLiteral("vehicle_status.arming_state")), [](double v) { return int(v) == 2; }, duration);
        air = spansWhere(_s(QStringLiteral("vehicle_land_detected.landed")), [](double v) { return v < 0.5; }, duration);
    } else {
        armed = spansWhere(_s(QStringLiteral("ARM.ArmState")), [](double v) { return v > 0.5; }, duration);
        if (armed.spans.isEmpty()) {
            // older logs: EV 10 armed / 11 disarmed
            if (const Series *ev = _s(QStringLiteral("EV.Id"))) {
                double a = -1;
                for (int i = 0; i < ev->t.size(); i++) {
                    if (int(ev->v[i]) == 10 && a < 0) a = ev->t[i];
                    if (int(ev->v[i]) == 11 && a >= 0) { armed.spans.append({a, ev->t[i]}); a = -1; }
                }
                if (a >= 0) armed.spans.append({a, duration});
            }
        }
        // airborne: armed and CTUN altitude above home > 1 m (the log has no land detector output)
        if (const Series *alt = _s(QStringLiteral("CTUN.Alt"))) {
            Window hi = spansWhere(alt, [](double v) { return v > 1.0; }, duration);
            for (const auto &s : hi.spans) {
                if (armed.spans.isEmpty() || armed.contains(s.first)) air.spans.append(s);
            }
        }
    }
    const Window &fw = !air.spans.isEmpty() ? air : armed;   // the window the flight metrics use
    metrics.insert(QStringLiteral("armedTime"), armed.total());
    metrics.insert(QStringLiteral("flightTime"), air.total());

    // ---- vibration ----------------------------------------------------------------------------
    // a common measure for both stacks: per 1 s window, the standard deviation of each accel axis
    // after removing its 0.2 s mean (ArduPilot computes VIBE this way on raw samples)
    Stat vib;
    QString vibHow;
    Series vibSeries;
    if (!px4) {
        Stat sx = statOf(_s(QStringLiteral("VIBE.VibeX")), &fw);
        Stat sy = statOf(_s(QStringLiteral("VIBE.VibeY")), &fw);
        Stat sz = statOf(_s(QStringLiteral("VIBE.VibeZ")), &fw);
        if (sx.n) {
            vib.max = std::max({sx.max, sy.max, sz.max});
            vib.mean = std::max({sx.mean, sy.mean, sz.mean});
            vib.n = sx.n;
            vibHow = tr("VIBE(FC 계산)");
            const Series *a = _s(QStringLiteral("VIBE.VibeX"));
            const Series *b = _s(QStringLiteral("VIBE.VibeY"));
            const Series *c = _s(QStringLiteral("VIBE.VibeZ"));
            for (int i = 0; a && b && c && i < a->t.size() && i < b->t.size() && i < c->t.size(); i++) {
                vibSeries.t.append(a->t[i]);
                vibSeries.v.append(std::max({a->v[i], b->v[i], c->v[i]}));
            }
        }
    } else {
        const Series *ax = _s(QStringLiteral("sensor_combined.accelerometer_m_s2[0]"));
        const Series *ay = _s(QStringLiteral("sensor_combined.accelerometer_m_s2[1]"));
        const Series *az = _s(QStringLiteral("sensor_combined.accelerometer_m_s2[2]"));
        if (ax && ay && az && ax->t.size() > 50) {
            const int nS = int(std::min({ax->t.size(), ay->t.size(), az->t.size()}));
            const double rate = nS / std::max(1.0, ax->t.last() - ax->t.first());
            const int half = std::max(1, int(rate * 0.1));   // 0.2 s centred mean
            const Series *axes[3] = {ax, ay, az};
            double wStart = ax->t.first();
            double acc[3] = {0, 0, 0};
            int cnt = 0;
            for (int i = half; i < nS - half; i++) {
                for (int k = 0; k < 3; k++) {
                    double mean = 0;
                    // running window would be faster; logs are ≤ 100 Hz here, so this stays small
                    for (int j = i - half; j <= i + half; j++) mean += axes[k]->v[j];
                    mean /= (2 * half + 1);
                    const double dv = axes[k]->v[i] - mean;
                    acc[k] += dv * dv;
                }
                cnt++;
                if (ax->t[i] - wStart >= 1.0) {
                    const double sd = std::sqrt(std::max({acc[0], acc[1], acc[2]}) / std::max(1, cnt));
                    vibSeries.t.append(wStart);
                    vibSeries.v.append(sd);
                    wStart = ax->t[i];
                    acc[0] = acc[1] = acc[2] = 0;
                    cnt = 0;
                }
            }
            vib = statOf(&vibSeries, &fw);
            vibHow = tr("sensor_combined 가속도(로그 기록 주기 %1 Hz)로 GCS 계산").arg(qRound(rate));
        }
        // the firmware's own metric, reported as is (its scale changed between PX4 versions)
        double metricMax = std::numeric_limits<double>::quiet_NaN();
        for (const QString &k : series.keys()) {
            if (k.startsWith(QLatin1String("vehicle_imu_status")) && k.endsWith(QLatin1String(".accel_vibration_metric"))) {
                const Stat s = statOf(_s(k), &fw);
                if (s.n && (!std::isfinite(metricMax) || s.max > metricMax)) metricMax = s.max;
            }
        }
        metrics.insert(QStringLiteral("px4VibrationMetricMax"), metricMax);
    }
    metrics.insert(QStringLiteral("vibrationMax"), vib.max);
    metrics.insert(QStringLiteral("vibrationMean"), vib.mean);
    charts.insert(QStringLiteral("vib"), chartOf(&vibSeries));

    // clipping: counter increase while armed/airborne
    double clip = std::numeric_limits<double>::quiet_NaN();
    auto increase = [&fw](const Series *s) -> double {
        if (!s) return std::numeric_limits<double>::quiet_NaN();
        double first = std::numeric_limits<double>::quiet_NaN();
        double last = first;
        for (int i = 0; i < s->t.size(); i++) {
            if (!fw.spans.isEmpty() && !fw.contains(s->t[i])) continue;
            if (!std::isfinite(first)) first = s->v[i];
            last = s->v[i];
        }
        return std::isfinite(first) ? std::max(0.0, last - first) : first;
    };
    for (const QString &k : series.keys()) {
        const bool isClip = px4 ? (k.startsWith(QLatin1String("vehicle_imu_status")) && k.contains(QLatin1String(".accel_clipping[")))
                                : (k.startsWith(QLatin1String("VIBE")) && k.contains(QLatin1String(".Clip")));
        if (!isClip) continue;
        const double inc = increase(_s(k));
        if (std::isfinite(inc)) clip = std::isfinite(clip) ? clip + inc : inc;
    }
    metrics.insert(QStringLiteral("clipping"), clip);

    if (!std::isfinite(vib.max) && !std::isfinite(clip)) {
        add(1, tr("진동: 미기록"), tr("이 로그에는 진동을 계산할 가속도 기록이 없습니다."), tr("FC 로그 설정(PX4 SDLOG_PROFILE / ArduPilot LOG_BITMASK)에서 IMU 기록을 켜면 다음부터 분석됩니다."));
    } else {
        const QString ref = tr("기준: 30 m/s² 미만 보통, 30 이상 문제 가능, 60 이상 대부분 위치·고도 유지 문제 (ArduPilot 진동 측정 문서). 0.2초 평균을 뺀 가속도의 1초 표준편차, 3축 중 최댓값.");
        const int lv = !std::isfinite(vib.max) ? 0 : vib.max >= 60 ? 2 : vib.max >= 30 ? 1 : 0;
        const int lc = !std::isfinite(clip) ? 0 : clip > 100 ? 2 : clip > 0 ? 1 : 0;
        const int l = std::max(lv, lc);
        QString d = tr("최대 %1 m/s² · 평균 %2 m/s² (%3)").arg(f1(vib.max), f1(vib.mean), vibHow.isEmpty() ? tr("미기록") : vibHow);
        d += tr(" · 가속도계 클리핑 %1회").arg(std::isfinite(clip) ? QString::number(qRound64(clip)) : tr("미기록"));
        if (px4 && std::isfinite(metrics.value(QStringLiteral("px4VibrationMetricMax")).toDouble())) {
            d += tr(" · PX4 진동 지표 최대 %1 (버전에 따라 단위가 달라 판정에는 쓰지 않음)").arg(f1(metrics.value(QStringLiteral("px4VibrationMetricMax")).toDouble(), 2));
        }
        add(l, l == 0 ? tr("진동: 정상") : l == 1 ? tr("진동: 주의") : tr("진동: 높음"), d + QStringLiteral("\n") + ref,
            l == 0 ? QString() : tr("프로펠러 균형·손상, 모터 베어링, FC 방진 마운트와 배선 고정을 점검하세요. 클리핑은 가속도계 측정 한계를 넘었다는 뜻으로 0이 정상입니다."));
    }

    // ---- motors -------------------------------------------------------------------------------
    QVector<const Series *> mot;
    double lo = 0, hi = 1;
    QString motorHow;
    // multicopters only: a plane's or helicopter's outputs are servos, not motors sharing the load
    bool multirotor = true;
    QString notMulti;
    if (px4) {
        const Stat vt = statOf(_s(QStringLiteral("vehicle_status.vehicle_type")));
        const Stat rw = statOf(_s(QStringLiteral("vehicle_status.is_rotary_wing")));
        if ((vt.n && int(vt.max) != 1) || (!vt.n && rw.n && rw.max < 0.5)) {
            multirotor = false;
            notMulti = tr("회전익이 아닌 기체");
        }
    } else {
        const int fc = int(params.value(QStringLiteral("FRAME_CLASS"), 1));
        if (!firmware.startsWith(QLatin1String("ArduCopter"))) {
            multirotor = false;
            notMulti = firmware.section(QLatin1Char(' '), 0, 0);
        } else if (fc == 6 || fc == 11 || fc == 13) {
            multirotor = false;
            notMulti = tr("헬리콥터 (FRAME_CLASS %1)").arg(fc);
        }
    }
    if (!multirotor) {
        // nothing collected
    } else if (px4) {
        for (int i = 0; i < 8; i++) {
            const Series *s = _s(QStringLiteral("actuator_motors.control[%1]").arg(i));
            if (s && statOf(s).n && std::isfinite(statOf(s).max)) mot.append(s);
        }
        motorHow = tr("actuator_motors (0~1)");
        if (mot.isEmpty()) {
            // older PX4: motor count from the rotor count or the vehicle type; without either, no guess
            int no = int(params.value(QStringLiteral("CA_ROTOR_COUNT"), 0));
            if (no <= 0) {
                static const QHash<int, int> byMavType = {{2, 4}, {13, 6}, {14, 8}, {15, 3}};
                no = byMavType.value(int(params.value(QStringLiteral("MAV_TYPE"), 0)), 0);
            }
            for (int i = 0; i < std::min(no, 8); i++) {
                if (const Series *s = _s(QStringLiteral("actuator_outputs.output[%1]").arg(i))) mot.append(s);
            }
            lo = params.value(QStringLiteral("PWM_MAIN_MIN"), 1000);
            hi = params.value(QStringLiteral("PWM_MAIN_MAX"), 2000);
            motorHow = tr("actuator_outputs PWM %1~%2").arg(lo).arg(hi);
        }
    } else {
        const int frame = int(params.value(QStringLiteral("FRAME_CLASS"), 1));
        static const QHash<int, int> motorsOf = {{1, 4}, {2, 6}, {3, 8}, {4, 8}, {5, 6}, {7, 3}, {10, 4}, {12, 8}, {14, 4}};
        const int nm = motorsOf.value(frame, 4);
        for (int i = 1; i <= nm; i++) {
            if (const Series *s = _s(QStringLiteral("RCOU.C%1").arg(i))) mot.append(s);
        }
        lo = params.value(QStringLiteral("MOT_PWM_MIN"), 0);
        hi = params.value(QStringLiteral("MOT_PWM_MAX"), 0);
        if (lo <= 0) lo = 1000;
        if (hi <= 0) hi = 2000;
        motorHow = tr("RCOU PWM %1~%2 (MOT_PWM_MIN/MAX)").arg(lo).arg(hi);
    }
    if (!multirotor) {
        add(0, tr("모터 출력: 해당 없음"), tr("%1 — 모터 간 출력 분석은 멀티콥터에만 합니다.").arg(notMulti), QString());
    } else if (armed.spans.isEmpty()) {
        add(0, tr("모터 출력: 시동 구간 없음"), tr("이 로그에는 시동을 건 구간이 없어 모터 출력을 판정하지 않습니다."), QString());
    } else if (mot.size() >= 3 && hi > lo) {
        const int nS = int(std::min_element(mot.begin(), mot.end(), [](const Series *a, const Series *b) { return a->t.size() < b->t.size(); })[0]->t.size());
        int satN = 0, cnt = 0;
        double spreadSum = 0;
        QVector<double> meanOf(mot.size(), 0.0);
        Series maxSeries;
        for (int i = 0; i < nS; i++) {
            const double t = mot[0]->t[i];
            if (!fw.spans.isEmpty() && !fw.contains(t)) continue;
            double mx = -1e9, mn = 1e9;
            bool ok = true;
            for (int k = 0; k < mot.size(); k++) {
                const double u = (mot[k]->v[i] - lo) / (hi - lo);
                if (!std::isfinite(u)) { ok = false; break; }
                mx = std::max(mx, u);
                mn = std::min(mn, u);
                meanOf[k] += u;
            }
            if (!ok) continue;
            cnt++;
            if (mx >= 0.95) satN++;
            spreadSum += mx - mn;
            maxSeries.t.append(t);
            maxSeries.v.append(mx * 100.0);
        }
        if (cnt > 10) {
            const double sat = 100.0 * satN / cnt;
            const double spread = 100.0 * spreadSum / cnt;
            double avg = 0;
            for (double &m : meanOf) { m = 100.0 * m / cnt; avg += m; }
            avg /= meanOf.size();
            double worstDev = 0;
            int worstIdx = 0;
            QStringList each;
            for (int k = 0; k < meanOf.size(); k++) {
                each << QStringLiteral("M%1 %2%").arg(k + 1).arg(f1(meanOf[k], 0));
                if (std::fabs(meanOf[k] - avg) > std::fabs(worstDev)) { worstDev = meanOf[k] - avg; worstIdx = k; }
            }
            metrics.insert(QStringLiteral("motorSaturation"), sat);
            metrics.insert(QStringLiteral("motorSpread"), spread);
            metrics.insert(QStringLiteral("motorMeans"), each.join(QStringLiteral(" · ")));
            charts.insert(QStringLiteral("motors"), chartOf(&maxSeries));
            const int ls = sat >= 20 ? 2 : sat >= 5 ? 1 : 0;
            const int lb = std::fabs(worstDev) >= 15 ? 2 : std::fabs(worstDev) >= 8 ? 1 : 0;
            const int l = std::max(ls, lb);
            add(l, l == 0 ? tr("모터 출력: 정상") : l == 1 ? tr("모터 출력: 주의") : tr("모터 출력: 문제"),
                tr("최대 출력(95% 이상) 시간 %1% · 모터 간 평균 편차 %2%p · 평균 %3 (%4)").arg(f1(sat), f1(spread), each.join(QStringLiteral(" · ")), motorHow)
                    + QStringLiteral("\n") + tr("기준(GCS 설정): 최대 출력 5% 이상 주의·20% 이상 문제, 한 모터가 평균에서 8%p 이상 주의·15%p 이상 문제. 최대 출력이 오래 이어지면 제어 여유가 없다는 뜻입니다 (PX4 Flight Review)."),
                l == 0 ? QString()
                       : (lb > 0 ? tr("M%1이(가) 평균보다 %2%p %3 — 무게중심 치우침, 해당 모터·프로펠러·ESC, 기체 비틀림을 점검하세요. ").arg(worstIdx + 1).arg(f1(std::fabs(worstDev), 0)).arg(worstDev > 0 ? tr("높음") : tr("낮음")) : QString())
                             + (ls > 0 ? tr("최대 출력이 잦으면 탑재 중량·배터리 전압·모터/프로펠러 조합을 확인하세요.") : QString()));
        }
    } else {
        add(0, tr("모터 출력: 미기록"), tr("이 로그에서 모터 출력 기록을 찾지 못했습니다."), QString());
    }

    // ---- battery ------------------------------------------------------------------------------
    const Series *volt = px4 ? _first({QStringLiteral("battery_status.voltage_v"), QStringLiteral("battery_status.voltage_filtered_v")}) : _s(QStringLiteral("BAT.Volt"));
    const Series *curr = px4 ? _s(QStringLiteral("battery_status.current_a")) : _s(QStringLiteral("BAT.Curr"));
    const Series *used = px4 ? _s(QStringLiteral("battery_status.discharged_mah")) : _s(QStringLiteral("BAT.CurrTot"));
    if (volt) {
        const Stat va = statOf(volt, nullptr, true);
        const Stat vf = statOf(volt, &fw, true);
        Stat ca = statOf(curr, &fw);
        if (std::isfinite(ca.max) && ca.max < 0) ca.max = std::numeric_limits<double>::quiet_NaN();   // PX4: -1 = no current sensor
        const Stat ua = statOf(used);
        int cells = int(params.value(QStringLiteral("BAT1_N_CELLS"), params.value(QStringLiteral("BAT_N_CELLS"), 0)));
        QString cellsHow = tr("파라미터");
        if (cells <= 0 && std::isfinite(va.max)) {
            cells = int(std::ceil(va.max / 4.25));
            cellsHow = tr("최고 전압 ÷ 4.25 V로 추정");
        }
        const double minCell = cells > 0 && std::isfinite(vf.min) ? vf.min / cells : std::numeric_limits<double>::quiet_NaN();
        metrics.insert(QStringLiteral("batteryMin"), vf.min);
        metrics.insert(QStringLiteral("batteryMax"), va.max);
        metrics.insert(QStringLiteral("batteryCells"), cells);
        metrics.insert(QStringLiteral("batteryMinCell"), minCell);
        metrics.insert(QStringLiteral("currentMax"), ca.max);
        metrics.insert(QStringLiteral("usedMah"), ua.max);
        charts.insert(QStringLiteral("battery"), chartOf(volt, 400));
        const int l = !std::isfinite(minCell) ? 1 : minCell < 3.3 ? 2 : minCell < 3.5 ? 1 : 0;
        add(l, l == 0 ? tr("배터리: 정상") : l == 1 ? tr("배터리: 주의") : tr("배터리: 과방전 위험"),
            tr("전압 %1 → 최저 %2 V (셀당 %3 V, %4S · %5) · 최대 전류 %6 A · 사용 %7 mAh")
                .arg(f1(va.max, 2), f1(vf.min, 2), f1(minCell, 2)).arg(cells).arg(cellsHow, f1(ca.max), f1(ua.max, 0))
                + QStringLiteral("\n") + tr("기준(일반 LiPo): 비행 중 셀당 최저 3.5 V 이상 정상, 3.3~3.5 V 주의, 3.3 V 미만 과방전 위험."),
            l == 0 ? QString() : tr("비행 시간을 줄이거나 저전압 페일세이프 설정값을 확인하고, 배터리 셀 편차·노화를 점검하세요."));
    } else {
        add(1, tr("배터리: 미기록"), tr("이 로그에 배터리 전압 기록이 없습니다."), QString());
    }

    // ---- GNSS --------------------------------------------------------------------------------
    const Series *sats = px4 ? _first({QStringLiteral("sensor_gps.satellites_used"), QStringLiteral("vehicle_gps_position.satellites_used")}) : _s(QStringLiteral("GPS.NSats"));
    const Series *hdop = px4 ? _first({QStringLiteral("sensor_gps.hdop"), QStringLiteral("vehicle_gps_position.hdop")}) : _s(QStringLiteral("GPS.HDop"));
    const Series *fix = px4 ? _first({QStringLiteral("sensor_gps.fix_type"), QStringLiteral("vehicle_gps_position.fix_type")}) : _s(QStringLiteral("GPS.Status"));
    if (sats) {
        const Stat ss = statOf(sats, &fw);
        const Stat hs = statOf(hdop, &fw, true);   // 0 = not reported
        const Stat fs = statOf(fix, &fw);
        metrics.insert(QStringLiteral("satsMin"), ss.min);
        metrics.insert(QStringLiteral("hdopMax"), hs.max);
        const bool lost3d = std::isfinite(fs.min) && fs.min < 3;
        const int l = (lost3d || (std::isfinite(ss.min) && ss.min < 6)) ? 2 : ((std::isfinite(ss.min) && ss.min < 10) || (std::isfinite(hs.max) && hs.max > 2.0)) ? 1 : 0;
        add(l, l == 0 ? tr("GNSS: 정상") : l == 1 ? tr("GNSS: 주의") : tr("GNSS: 문제"),
            tr("비행 중 위성 최소 %1개 · HDOP 최대 %2%3").arg(f1(ss.min, 0), f1(hs.max, 2), lost3d ? tr(" · 3D 고정 해제 있음") : QString())
                + QStringLiteral("\n") + tr("기준(GCS 설정): 위성 10개 이상·HDOP 2.0 이하 정상, 위성 6개 미만이나 3D 고정 해제는 문제."),
            l == 0 ? QString() : tr("주변 차폐물·전파 간섭(영상 송신기, 배선)과 GPS 안테나 위치를 확인하고, 위성이 충분히 잡힌 뒤 이륙하세요."));
    } else {
        add(0, tr("GNSS: 미기록"), tr("이 로그에 GNSS 기록이 없습니다 (실내·Non-GPS 비행이면 정상)."), QString());
    }

    // ---- estimator -----------------------------------------------------------------------------
    QStringList ekfKeys;
    if (px4) {
        ekfKeys = {QStringLiteral("estimator_status.vel_test_ratio"), QStringLiteral("estimator_status.pos_test_ratio"),
                   QStringLiteral("estimator_status.hgt_test_ratio"), QStringLiteral("estimator_status.mag_test_ratio")};
    } else {
        const QString k = _s(QStringLiteral("XKF4.SV")) ? QStringLiteral("XKF4") : QStringLiteral("NKF4");
        ekfKeys = {k + QStringLiteral(".SV"), k + QStringLiteral(".SP"), k + QStringLiteral(".SH"), k + QStringLiteral(".SM")};
    }
    static const QStringList ekfNames = {QStringLiteral("속도"), QStringLiteral("위치"), QStringLiteral("고도"), QStringLiteral("자력계")};
    QStringList ekfParts;
    double ekfWorst = 0;
    double ekfOver = 0;
    bool ekfAny = false;
    for (int i = 0; i < ekfKeys.size(); i++) {
        const Series *s = _s(ekfKeys[i]);
        if (!s) continue;
        ekfAny = true;
        const Stat st = statOf(s, &fw);
        if (!std::isfinite(st.max)) continue;
        ekfParts << QStringLiteral("%1 %2").arg(ekfNames[i], f1(st.max, 2));
        ekfWorst = std::max(ekfWorst, st.max);
        // time spent above 1.0 (innovation rejected)
        for (int j = 1; j < s->t.size(); j++) {
            if (s->v[j] > 1.0 && (fw.spans.isEmpty() || fw.contains(s->t[j]))) ekfOver += s->t[j] - s->t[j - 1];
        }
    }
    if (ekfAny) {
        metrics.insert(QStringLiteral("ekfMaxRatio"), ekfWorst);
        const int l = ekfOver > 2.0 ? 2 : ekfWorst > 1.0 ? 1 : 0;
        add(l, l == 0 ? tr("위치 추정(EKF): 정상") : l == 1 ? tr("위치 추정(EKF): 주의") : tr("위치 추정(EKF): 문제"),
            tr("검사 비율 최대 %1 · 1.0 초과 %2초").arg(ekfParts.join(QStringLiteral(" · ")), f1(ekfOver))
                + QStringLiteral("\n") + tr("검사 비율 1.0을 넘으면 그 센서 값이 추정에서 거부된 것입니다 (EKF 혁신 검사)."),
            l == 0 ? QString() : tr("자력계는 주변 금속·전원선, 고도는 기압계 바람막이, 속도·위치는 GPS와 진동을 함께 점검하세요."));
    }

    // ---- CPU ---------------------------------------------------------------------------------
    const Series *cpu = px4 ? _s(QStringLiteral("cpuload.load")) : _s(QStringLiteral("PM.Load"));
    if (cpu) {
        const Stat cs = statOf(cpu, &fw);
        const double pct = px4 ? cs.max * 100.0 : cs.max / 10.0;   // ArduPilot PM.Load is in 0.1 %
        metrics.insert(QStringLiteral("cpuMax"), pct);
        const int l = pct >= 95 ? 2 : pct >= 80 ? 1 : 0;
        if (l > 0) {
            add(l, tr("FC 처리 부하: 높음"), tr("최대 %1%").arg(f1(pct, 0)), tr("로그 기록량·추가 기능(스크립트, 고속 로그)을 줄이세요."));
        }
    }

    // ---- RC / failsafe -------------------------------------------------------------------------
    if (px4) {
        const Series *rc = _s(QStringLiteral("input_rc.rc_lost"));
        double lost = 0;
        for (int i = 1; rc && i < rc->t.size(); i++) {
            if (rc->v[i] > 0.5 && (armed.spans.isEmpty() || armed.contains(rc->t[i]))) lost += rc->t[i] - rc->t[i - 1];
        }
        if (lost > 0.5) add(1, tr("조종기 신호: 끊김 있음"), tr("시동 중 조종기 신호 없음 %1초").arg(f1(lost)), tr("조종기 거리·안테나·수신기 위치를 확인하세요."));
        const Series *fsS = _s(QStringLiteral("vehicle_status.failsafe"));
        double fsT = 0;
        for (int i = 1; fsS && i < fsS->t.size(); i++) {
            if (fsS->v[i - 1] > 0.5 && (armed.spans.isEmpty() || armed.contains(fsS->t[i]))) fsT += fsS->t[i] - fsS->t[i - 1];
        }
        if (fsT > 0.5) add(2, tr("페일세이프 동작"), tr("시동 중 페일세이프 상태 %1초").arg(f1(fsT)), tr("아래 FC 메시지에서 원인(배터리·통신·조종기·지오펜스)을 확인하세요."));
    }

    // ---- FC messages ---------------------------------------------------------------------------
    QVariantList important;
    int errN = 0, warnN = 0;
    for (const QVariant &v : messages) {
        const QVariantMap m = v.toMap();
        const int lvl = m.value(QStringLiteral("level")).toInt();
        if (lvl <= 3) errN++;
        else if (lvl == 4) warnN++;
        if (lvl <= 4) important.append(m);
    }
    metrics.insert(QStringLiteral("fcErrors"), errN);
    metrics.insert(QStringLiteral("fcWarnings"), warnN);
    if (errN > 0) {
        add(1, tr("FC 오류 메시지 %1건").arg(errN), tr("아래 'FC 메시지' 목록에서 내용과 시각을 확인하세요 (경고 %1건 포함 목록).").arg(warnN), QString());
    }

    // ---- altitude chart -------------------------------------------------------------------------
    if (px4) {
        if (const Series *z = _s(QStringLiteral("vehicle_local_position.z"))) charts.insert(QStringLiteral("alt"), chartOf(z, 400, -1.0));
    } else if (const Series *a = _s(QStringLiteral("CTUN.Alt"))) {
        charts.insert(QStringLiteral("alt"), chartOf(a, 400));
    }

    // a log without an armed period (bench, parameter work): values are shown for reference, not judged
    if (armed.spans.isEmpty()) {
        for (QVariant &v : findings) {
            QVariantMap f = v.toMap();
            if (f.value(QStringLiteral("level")).toInt() > 0 && !f.value(QStringLiteral("title")).toString().contains(tr("미기록"))) {
                f[QStringLiteral("level")] = 0;
                f[QStringLiteral("title")] = f.value(QStringLiteral("title")).toString().section(QLatin1Char(':'), 0, 0) + tr(": 참고 (시동 구간 없음)");
                f[QStringLiteral("action")] = QString();
            }
            v = f;
        }
        findings.prepend(QVariantMap{{QStringLiteral("level"), 0}, {QStringLiteral("title"), tr("시동 구간 없는 로그")},
                                     {QStringLiteral("detail"), tr("이 로그에는 시동을 건 구간이 없습니다. 아래 값은 지상 상태의 참고값이며 판정하지 않습니다.")},
                                     {QStringLiteral("action"), QString()}});
    }

    // overall
    int worst = 0;
    for (const QVariant &f : findings) worst = std::max(worst, f.toMap().value(QStringLiteral("level")).toInt());

    return QVariantMap{
        {QStringLiteral("ok"), true},
        {QStringLiteral("format"), format},
        {QStringLiteral("file"), QFileInfo(path).fileName()},
        {QStringLiteral("path"), path},
        {QStringLiteral("fileSize"), size},
        {QStringLiteral("firmware"), firmware},
        {QStringLiteral("board"), board},
        {QStringLiteral("startUtc"), startUtcUs > 0 ? QDateTime::fromMSecsSinceEpoch(startUtcUs / 1000, QTimeZone::utc()).toString(Qt::ISODate) : QString()},
        {QStringLiteral("duration"), duration},
        {QStringLiteral("armedTime"), armed.total()},
        {QStringLiteral("flightTime"), air.total()},
        {QStringLiteral("metrics"), metrics},
        {QStringLiteral("findings"), findings},
        {QStringLiteral("worst"), worst},
        {QStringLiteral("messages"), important.mid(0, 80)},
        {QStringLiteral("messageCount"), messages.size()},
        {QStringLiteral("series"), charts},
        {QStringLiteral("analyzedAt"), QDateTime::currentDateTime().toString(Qt::ISODate)},
    };
}

QVariantMap MLFcLog::analyze(const QString &path)
{
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) {
        return QVariantMap{{QStringLiteral("ok"), false}, {QStringLiteral("error"), tr("파일을 열 수 없습니다: %1").arg(path)}};
    }
    const qint64 n = f.size();
    if (n < 64) {
        return QVariantMap{{QStringLiteral("ok"), false}, {QStringLiteral("error"), tr("파일이 비어 있거나 너무 작습니다")}};
    }
    const uchar *d = f.map(0, n);
    QByteArray buf;
    if (!d) {
        buf = f.readAll();
        d = reinterpret_cast<const uchar *>(buf.constData());
    }
    MLFcLog log;
    bool ok = false;
    if (n >= 7 && d[0] == 0x55 && d[1] == 0x4c && d[2] == 0x6f && d[3] == 0x67) {
        ok = log.parseULog(d, n);
    } else if (d[0] == 0xA3 && d[1] == 0x95) {
        ok = log.parseDataFlash(d, n);
    } else {
        log.error = tr("PX4 .ulg 또는 ArduPilot .bin 로그가 아닙니다");
    }
    if (!ok) {
        return QVariantMap{{QStringLiteral("ok"), false}, {QStringLiteral("error"), log.error}};
    }
    return log.report(path, n);
}
