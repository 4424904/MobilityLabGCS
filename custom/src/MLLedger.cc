#include "MLLedger.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QDateTime>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QMap>
#include <QtCore/QRegularExpression>
#include <QtCore/QSaveFile>
#include <QtCore/QTextStream>
#include <QtCore/QtMath>
// Reading the .xlsx package uses QGC's archive support (libarchive); writing uses the small ZIP writer
// below (stored entries). No Qt private API (QZipReader/Writer move between Qt modules).
#ifdef MLLEDGER_TEST_QZIP
#include <QtGui/private/qzipreader_p.h>
#else
#include "QGCCompression.h"
#endif

#include <algorithm>
#include <cmath>
#include <numeric>
#include <limits>

namespace {

QString tr(const char *s) { return QCoreApplication::translate("MLLedger", s); }

// sheet order, A = 0 (tools/ledger/make_template.py)
const QStringList kKeys{
    QStringLiteral("year"), QStringLiteral("project"), QStringLiteral("consortium"), QStringLiteral("date"),
    QStringLiteral("site"), QStringLiteral("purpose"), QStringLiteral("result"), QStringLiteral("vtype"),
    QStringLiteral("vform"), QStringLiteral("approval"), QStringLiteral("photo"), QStringLiteral("special"),
    QStringLiteral("toTime"), QStringLiteral("toLat"), QStringLiteral("toLon"),
    QStringLiteral("ldTime"), QStringLiteral("ldLat"), QStringLiteral("ldLon"),
    QStringLiteral("dist"), QStringLiteral("maxAlt"),
    QStringLiteral("wp1Time"), QStringLiteral("wp1Lat"), QStringLiteral("wp1Lon"),
    QStringLiteral("wp2Time"), QStringLiteral("wp2Lat"), QStringLiteral("wp2Lon"),
    QStringLiteral("sysid"), QStringLiteral("pilot"), QStringLiteral("flightTime"), QStringLiteral("maxSpeed"),
    QStringLiteral("batt"), QStringLiteral("minVolt"), QStringLiteral("minSats"), QStringLiteral("linkLost"),
    QStringLiteral("modes"), QStringLiteral("fcJudge"), QStringLiteral("fcNote"), QStringLiteral("firmware"),
    QStringLiteral("key"), QStringLiteral("note")};
// columns written as numbers (everything else is text, so times keep "HH:MM:SS" and dates "YYYYMMDD")
const QStringList kNumeric{QStringLiteral("toLat"), QStringLiteral("toLon"), QStringLiteral("ldLat"), QStringLiteral("ldLon"),
                           QStringLiteral("dist"), QStringLiteral("maxAlt"), QStringLiteral("wp1Lat"), QStringLiteral("wp1Lon"),
                           QStringLiteral("wp2Lat"), QStringLiteral("wp2Lon"), QStringLiteral("sysid"), QStringLiteral("maxSpeed"),
                           QStringLiteral("minVolt"), QStringLiteral("minSats"), QStringLiteral("linkLost")};
const QString kSheetName = QStringLiteral("비행로그기록부");
constexpr int kFirstDataRow = 4;
const double kNaN = std::numeric_limits<double>::quiet_NaN();

// ---------- record → rows ---------------------------------------------------------------------------

struct S {
    double t, lat, lon, alt, gs, pct, volt;
    int sats, lost, armed, wp;
    QString mode;
};

double fnum(const QString &s)
{
    bool ok = false;
    const double v = s.toDouble(&ok);
    return ok ? v : kNaN;
}

bool validLL(const S &s)
{
    return !std::isnan(s.lat) && !std::isnan(s.lon) && !(qFuzzyIsNull(s.lat) && qFuzzyIsNull(s.lon));
}

double hav(double la1, double lo1, double la2, double lo2)
{
    const double R = 6371008.8, p1 = qDegreesToRadians(la1), p2 = qDegreesToRadians(la2);
    const double dp = p2 - p1, dl = qDegreesToRadians(lo2 - lo1);
    const double a = std::sin(dp / 2) * std::sin(dp / 2) + std::cos(p1) * std::cos(p2) * std::sin(dl / 2) * std::sin(dl / 2);
    return 2 * R * std::asin(std::min(1.0, std::sqrt(a)));
}

QString hms(const QDateTime &t) { return t.toString(QStringLiteral("HH:mm:ss")); }

QString mmss(double s)
{
    const int x = qRound(s);
    return x >= 3600 ? QStringLiteral("%1:%2:%3").arg(x / 3600).arg((x / 60) % 60, 2, 10, QLatin1Char('0')).arg(x % 60, 2, 10, QLatin1Char('0'))
                     : QStringLiteral("%1:%2").arg(x / 60).arg(x % 60, 2, 10, QLatin1Char('0'));
}

// MAV_TYPE → (기체 종류, 형식)
QPair<QString, QString> typeOf(int mavType, const QString &typeStr)
{
    switch (mavType) {
    case 2:  return {QStringLiteral("무인멀티콥터"), QStringLiteral("쿼드콥터")};
    case 13: return {QStringLiteral("무인멀티콥터"), QStringLiteral("헥사콥터")};
    case 14: return {QStringLiteral("무인멀티콥터"), QStringLiteral("옥토콥터")};
    case 15: return {QStringLiteral("무인멀티콥터"), QStringLiteral("트라이콥터")};
    case 4:  return {QStringLiteral("무인헬리콥터"), QStringLiteral("싱글로터")};
    case 3:  return {QStringLiteral("무인헬리콥터"), QStringLiteral("동축로터")};
    case 1:  return {QStringLiteral("무인비행기"), QStringLiteral("고정익")};
    case 19: case 20: case 21: case 22: case 23: case 24: case 25:
        return {QStringLiteral("무인비행기"), QStringLiteral("수직이착륙")};
    default: break;
    }
    const QString t = typeStr.toLower();
    if (t.contains(QLatin1String("quad")))  return {QStringLiteral("무인멀티콥터"), QStringLiteral("쿼드콥터")};
    if (t.contains(QLatin1String("hexa")))  return {QStringLiteral("무인멀티콥터"), QStringLiteral("헥사콥터")};
    if (t.contains(QLatin1String("octo")))  return {QStringLiteral("무인멀티콥터"), QStringLiteral("옥토콥터")};
    if (t.contains(QLatin1String("coax")))  return {QStringLiteral("무인헬리콥터"), QStringLiteral("동축로터")};
    if (t.contains(QLatin1String("heli")))  return {QStringLiteral("무인헬리콥터"), QStringLiteral("싱글로터")};
    if (t.contains(QLatin1String("vtol")))  return {QStringLiteral("무인비행기"), QStringLiteral("수직이착륙")};
    if (t.contains(QLatin1String("fixed"))) return {QStringLiteral("무인비행기"), QStringLiteral("고정익")};
    return {QString(), QString()};
}

QVariantMap readJson(const QString &file)
{
    QFile f(file);
    if (!f.open(QIODevice::ReadOnly)) {
        return {};
    }
    return QJsonDocument::fromJson(f.readAll()).object().toVariantMap();
}

QString siteNear(double lat, double lon)
{
    struct Site { const char *name; double lat, lon, r; };
    static const Site sites[] = {{"화성드론비행시험장", 37.19620, 126.83140, 1500.0}};
    for (const Site &s : sites) {
        if (hav(lat, lon, s.lat, s.lon) <= s.r) {
            return QString::fromUtf8(s.name);
        }
    }
    return QString();
}

// ---------- xlsx helpers --------------------------------------------------------------------------

QString xmlUnescape(const QString &in)
{
    static const QRegularExpression re(QStringLiteral("&(#x[0-9A-Fa-f]+|#[0-9]+|amp|lt|gt|quot|apos);"));
    QString out;
    out.reserve(in.size());
    qsizetype last = 0;
    auto it = re.globalMatch(in);
    while (it.hasNext()) {
        const auto m = it.next();
        out += in.mid(last, m.capturedStart() - last);
        const QString e = m.captured(1);
        if (e.startsWith(QLatin1String("#x"))) {
            const char32_t cp = char32_t(e.mid(2).toUInt(nullptr, 16));
            out += QString::fromUcs4(&cp, 1);
        } else if (e.startsWith(QLatin1Char('#'))) {
            const char32_t cp = char32_t(e.mid(1).toUInt());
            out += QString::fromUcs4(&cp, 1);
        } else if (e == QLatin1String("amp")) {
            out += QLatin1Char('&');
        } else if (e == QLatin1String("lt")) {
            out += QLatin1Char('<');
        } else if (e == QLatin1String("gt")) {
            out += QLatin1Char('>');
        } else if (e == QLatin1String("quot")) {
            out += QLatin1Char('"');
        } else {
            out += QLatin1Char('\'');
        }
        last = m.capturedEnd();
    }
    out += in.mid(last);
    return out;
}

QString xmlEscape(const QString &s)
{
    QString o;
    o.reserve(s.size() + 8);
    for (const QChar c : s) {
        switch (c.unicode()) {
        case '&': o += QLatin1String("&amp;"); break;
        case '<': o += QLatin1String("&lt;"); break;
        case '>': o += QLatin1String("&gt;"); break;
        case '"': o += QLatin1String("&quot;"); break;
        default:
            if (c.unicode() < 0x20 && c != QLatin1Char('\n') && c != QLatin1Char('\t')) {
                continue;       // control characters are not allowed in XML 1.0
            }
            o += c;
        }
    }
    return o;
}

QString colName(int i)      // 0 → A
{
    QString s;
    int n = i + 1;
    while (n > 0) {
        const int r = (n - 1) % 26;
        s.prepend(QChar(u'A' + r));
        n = (n - 1) / 26;
    }
    return s;
}

int colIndex(const QString &ref)    // "AB12" → 27
{
    int n = 0;
    for (const QChar c : ref) {
        if (c >= u'A' && c <= u'Z') {
            n = n * 26 + (c.unicode() - u'A' + 1);
        } else {
            break;
        }
    }
    return n - 1;
}

QString attr(const QString &tag, const QString &name)
{
    const QRegularExpression re(QStringLiteral("\\b%1=\"([^\"]*)\"").arg(name));
    const auto m = re.match(tag);
    return m.hasMatch() ? m.captured(1) : QString();
}

QString textOf(const QString &xml)  // concatenated <t> contents (shared string or inline string)
{
    static const QRegularExpression re(QStringLiteral("<t(?:\\s[^>]*)?>(.*?)</t>"), QRegularExpression::DotMatchesEverythingOption);
    QString s;
    auto it = re.globalMatch(xml);
    while (it.hasNext()) {
        s += xmlUnescape(it.next().captured(1));
    }
    return s;
}

struct Cell {
    QString xml;            // the whole <c …/> or <c …>…</c>
    QString style;          // s attribute
    QString value;          // decoded text / number as text; empty when blank
};
struct Row {
    int r = 0;
    QString open;           // "<row …>" (without the closing >… handled on rebuild)
    QMap<int, Cell> cells;
    bool hasValue() const
    {
        for (const Cell &c : cells) {
            if (!c.value.isEmpty()) {
                return true;
            }
        }
        return false;
    }
};

Row parseRow(const QString &xml, const QStringList &sst)
{
    static const QRegularExpression reOpen(QStringLiteral("^<row\\b[^>]*?(/?)>"));
    static const QRegularExpression reCell(QStringLiteral("<c\\b([^>]*?)(?:/>|>(.*?)</c>)"), QRegularExpression::DotMatchesEverythingOption);
    static const QRegularExpression reV(QStringLiteral("<v>(.*?)</v>"), QRegularExpression::DotMatchesEverythingOption);
    Row row;
    const auto mo = reOpen.match(xml);
    row.open = mo.captured(0);
    if (row.open.endsWith(QLatin1String("/>"))) {
        row.open.chop(2);
        row.open += QLatin1Char('>');
    }
    row.r = attr(row.open, QStringLiteral("r")).toInt();
    auto it = reCell.globalMatch(xml);
    while (it.hasNext()) {
        const auto m = it.next();
        Cell c;
        c.xml = m.captured(0);
        const QString a = m.captured(1), body = m.captured(2);
        c.style = attr(a, QStringLiteral("s"));
        const QString t = attr(a, QStringLiteral("t"));
        if (t == QLatin1String("s")) {
            const int i = xmlUnescape(reV.match(body).captured(1)).toInt();
            c.value = (i >= 0 && i < sst.size()) ? sst.at(i) : QString();
        } else if (t == QLatin1String("inlineStr")) {
            c.value = textOf(body);
        } else {
            c.value = xmlUnescape(reV.match(body).captured(1));
        }
        row.cells[colIndex(attr(a, QStringLiteral("r")))] = c;
    }
    return row;
}

QString cellXml(int col, int r, const QString &style, const QVariant &v, bool numeric)
{
    const QString ref = colName(col) + QString::number(r);
    const QString s = style.isEmpty() ? QString() : QStringLiteral(" s=\"%1\"").arg(style);
    const QString text = v.toString();
    if (text.isEmpty()) {
        return QStringLiteral("<c r=\"%1\"%2/>").arg(ref, s);
    }
    if (numeric) {
        bool ok = false;
        const double d = v.toDouble(&ok);
        if (ok && std::isfinite(d)) {
            return QStringLiteral("<c r=\"%1\"%2><v>%3</v></c>").arg(ref, s, QString::number(d, 'g', 12));
        }
    }
    return QStringLiteral("<c r=\"%1\"%2 t=\"inlineStr\"><is><t xml:space=\"preserve\">%3</t></is></c>").arg(ref, s, xmlEscape(text));
}

// re-address a cell copied from another row ("<c r=\"B4\" …" → "<c r=\"B9\" …")
QString moveCell(const QString &xml, int r)
{
    static const QRegularExpression re(QStringLiteral("(<c\\b[^>]*?\\br=\")([A-Z]+)\\d+(\")"));
    QString x = xml;
    return x.replace(re, QStringLiteral("\\1\\2%1\\3").arg(r));
}

QString rowOpen(const QString &open, int r)
{
    static const QRegularExpression re(QStringLiteral("\\br=\"\\d+\""));
    QString o = open.isEmpty() ? QStringLiteral("<row r=\"0\">") : open;
    return o.replace(re, QStringLiteral("r=\"%1\"").arg(r));
}

// ---- zip package in / out -------------------------------------------------------------------------

bool readZip(const QString &path, QStringList &names, QMap<QString, QByteArray> &data)
{
#ifdef MLLEDGER_TEST_QZIP
    QZipReader zr(path);
    if (!zr.isReadable() || zr.status() != QZipReader::NoError) {
        return false;
    }
    for (const auto &e : zr.fileInfoList()) {
        if (e.isFile) {
            names << e.filePath;
            data[e.filePath] = zr.fileData(e.filePath);
        }
    }
    return !names.isEmpty();
#else
    const QStringList all = QGCCompression::listArchive(path, QGCCompression::Format::ZIP);
    for (const QString &n : all) {
        if (n.endsWith(QLatin1Char('/'))) {
            continue;
        }
        names << n;
        data[n] = QGCCompression::extractFileData(path, n, QGCCompression::Format::ZIP);
    }
    return !names.isEmpty();
#endif
}

quint32 crc32Of(const QByteArray &d)
{
    static quint32 table[256];
    static bool init = false;
    if (!init) {
        for (quint32 i = 0; i < 256; i++) {
            quint32 c = i;
            for (int k = 0; k < 8; k++) {
                c = (c & 1) ? 0xEDB88320u ^ (c >> 1) : c >> 1;
            }
            table[i] = c;
        }
        init = true;
    }
    quint32 c = 0xFFFFFFFFu;
    for (const char ch : d) {
        c = table[(c ^ quint8(ch)) & 0xFF] ^ (c >> 8);
    }
    return c ^ 0xFFFFFFFFu;
}

// ZIP with stored (uncompressed) entries, UTF-8 names — readable by Excel, LibreOffice and every zip tool
QByteArray writeZip(const QStringList &names, const QMap<QString, QByteArray> &data)
{
    QByteArray out, cd;
    auto u16 = [](QByteArray &b, quint16 v) { b.append(char(v & 0xFF)); b.append(char(v >> 8)); };
    auto u32 = [](QByteArray &b, quint32 v) { for (int i = 0; i < 4; i++) b.append(char((v >> (8 * i)) & 0xFF)); };
    const QDateTime now = QDateTime::currentDateTime();
    const quint16 dosTime = quint16((now.time().hour() << 11) | (now.time().minute() << 5) | (now.time().second() / 2));
    const quint16 dosDate = quint16(((now.date().year() - 1980) << 9) | (now.date().month() << 5) | now.date().day());
    int count = 0;
    for (const QString &n : names) {
        const QByteArray name = n.toUtf8(), body = data.value(n);
        const quint32 crc = crc32Of(body), size = quint32(body.size()), offset = quint32(out.size());
        u32(out, 0x04034b50); u16(out, 20); u16(out, 0x0800); u16(out, 0); u16(out, dosTime); u16(out, dosDate);
        u32(out, crc); u32(out, size); u32(out, size); u16(out, quint16(name.size())); u16(out, 0);
        out += name;
        out += body;
        u32(cd, 0x02014b50); u16(cd, 20); u16(cd, 20); u16(cd, 0x0800); u16(cd, 0); u16(cd, dosTime); u16(cd, dosDate);
        u32(cd, crc); u32(cd, size); u32(cd, size); u16(cd, quint16(name.size())); u16(cd, 0); u16(cd, 0);
        u16(cd, 0); u16(cd, 0); u32(cd, 0); u32(cd, offset);
        cd += name;
        count++;
    }
    const quint32 cdOffset = quint32(out.size());
    out += cd;
    u32(out, 0x06054b50); u16(out, 0); u16(out, 0); u16(out, quint16(count)); u16(out, quint16(count));
    u32(out, quint32(cd.size())); u32(out, cdOffset); u16(out, 0);
    return out;
}

struct Book {
    QString error;
    QStringList entries;
    QMap<QString, QByteArray> data;
    QString sheetPath;          // e.g. xl/worksheets/sheet1.xml
    QStringList sst;
};

Book openBook(const QString &path)
{
    Book b;
    if (!readZip(path, b.entries, b.data) || !b.data.contains(QStringLiteral("xl/workbook.xml"))) {
        b.error = tr("기록부 파일을 열 수 없습니다 (엑셀 .xlsx 파일이 아니거나 손상됨)");
        return b;
    }
    const QString wb = QString::fromUtf8(b.data.value(QStringLiteral("xl/workbook.xml")));
    const QString rels = QString::fromUtf8(b.data.value(QStringLiteral("xl/_rels/workbook.xml.rels")));
    static const QRegularExpression reSheet(QStringLiteral("<sheet\\b[^>]*/?>"));
    QString rid, firstRid;
    auto it = reSheet.globalMatch(wb);
    while (it.hasNext()) {
        const QString tag = it.next().captured(0);
        const QString id = attr(tag, QStringLiteral("r:id"));
        if (firstRid.isEmpty()) {
            firstRid = id;
        }
        if (xmlUnescape(attr(tag, QStringLiteral("name"))) == kSheetName) {
            rid = id;
        }
    }
    if (rid.isEmpty()) {
        rid = firstRid;     // renamed sheet: the first sheet is the ledger
    }
    static const QRegularExpression reRel(QStringLiteral("<Relationship\\b[^>]*/?>"));
    auto rt = reRel.globalMatch(rels);
    while (rt.hasNext()) {
        const QString tag = rt.next().captured(0);
        if (attr(tag, QStringLiteral("Id")) == rid) {
            QString t = attr(tag, QStringLiteral("Target"));
            b.sheetPath = t.startsWith(QLatin1Char('/')) ? t.mid(1) : QStringLiteral("xl/") + t;
        }
    }
    if (b.sheetPath.isEmpty() || !b.data.contains(b.sheetPath)) {
        b.error = tr("기록부 시트를 찾지 못했습니다");
        return b;
    }
    const QString sst = QString::fromUtf8(b.data.value(QStringLiteral("xl/sharedStrings.xml")));
    static const QRegularExpression reSi(QStringLiteral("<si>(.*?)</si>|<si/>"), QRegularExpression::DotMatchesEverythingOption);
    auto st = reSi.globalMatch(sst);
    while (st.hasNext()) {
        b.sst << textOf(st.next().captured(1));
    }
    return b;
}

// sheet XML split around <sheetData>, rows parsed
struct Sheet {
    QString head, tail;
    QList<QString> rowXml;
    QList<Row> rows;
};

bool splitSheet(const QString &xml, const QStringList &sst, Sheet &sh)
{
    const qsizetype a = xml.indexOf(QLatin1String("<sheetData"));
    if (a < 0) {
        return false;
    }
    const qsizetype aEnd = xml.indexOf(QLatin1Char('>'), a);
    if (xml.at(aEnd - 1) == QLatin1Char('/')) {      // <sheetData/>
        sh.head = xml.left(a) + QStringLiteral("<sheetData>");
        sh.tail = QStringLiteral("</sheetData>") + xml.mid(aEnd + 1);
        return true;
    }
    const qsizetype b = xml.indexOf(QLatin1String("</sheetData>"), aEnd);
    if (b < 0) {
        return false;
    }
    sh.head = xml.left(aEnd + 1);
    sh.tail = xml.mid(b);
    const QString body = xml.mid(aEnd + 1, b - aEnd - 1);
    static const QRegularExpression reRow(QStringLiteral("<row\\b[^>]*?/>|<row\\b[^>]*>.*?</row>"), QRegularExpression::DotMatchesEverythingOption);
    auto it = reRow.globalMatch(body);
    while (it.hasNext()) {
        const QString rx = it.next().captured(0);
        sh.rowXml << rx;
        sh.rows << parseRow(rx, sst);
    }
    return true;
}

} // namespace

const QStringList &MLLedger::keys()
{
    return kKeys;
}

QVariantList MLLedger::draft(const QString &recordDir)
{
    QVariantList out;
    const QVariantMap meta = readJson(QDir(recordDir).filePath(QStringLiteral("meta.json")));
    const QString stamp = meta.value(QStringLiteral("stamp"), QFileInfo(recordDir).fileName()).toString();
    const QString kind = meta.value(QStringLiteral("kind")).toString();
    const QDateTime t0 = QDateTime::fromString(stamp, QStringLiteral("yyyyMMdd_HHmmss"));
    QFile f(QDir(recordDir).filePath(QStringLiteral("track.csv")));
    if (!t0.isValid() || !f.open(QIODevice::ReadOnly | QIODevice::Text)) {
        return out;
    }
    QTextStream ts(&f);
    ts.readLine();
    QMap<int, QVector<S>> per;
    while (!ts.atEnd()) {
        const QStringList c = ts.readLine().split(QLatin1Char(','));
        if (c.size() < 21) {
            continue;
        }
        S s;
        s.t = fnum(c[0]); s.lat = fnum(c[2]); s.lon = fnum(c[3]); s.alt = fnum(c[4]); s.gs = fnum(c[7]);
        s.pct = fnum(c[12]); s.volt = fnum(c[13]);
        s.sats = c[15].isEmpty() ? -1 : c[15].toInt();
        s.lost = c[17].toInt(); s.armed = c[18].toInt(); s.mode = c[20].trimmed();
        s.wp = c.size() > 21 && !c[21].trimmed().isEmpty() ? c[21].toInt() : -1;
        per[c[1].toInt()] << s;
    }
    const QVariantMap vehMeta = meta.value(QStringLiteral("vehicles")).toMap();
    const QVariantMap fc = readJson(QDir(recordDir).filePath(QStringLiteral("fclog.json")));
    const bool fcFor1 = !fc.isEmpty() && fc.value(QStringLiteral("ok")).toBool() && per.size() == 1;

    for (auto pv = per.cbegin(); pv != per.cend(); ++pv) {
        const int sysid = pv.key();
        const QVector<S> &v = pv.value();
        const QVariantMap vm = vehMeta.value(QString::number(sysid)).toMap();
        // airborne: armed and more than 1 m above the takeoff point; flights split by ≥10 s on the ground
        QList<QPair<int, int>> segs;
        int a = -1, lastAir = -1;
        for (int i = 0; i < v.size(); i++) {
            const bool air = v[i].armed && !std::isnan(v[i].alt) && v[i].alt > 1.0;
            if (!air) {
                continue;
            }
            if (a >= 0 && v[i].t - v[lastAir].t > 10.0) {
                segs << qMakePair(a, lastAir);
                a = -1;
            }
            if (a < 0) {
                a = i;
            }
            lastAir = i;
        }
        if (a >= 0) {
            segs << qMakePair(a, lastAir);
        }
        int no = 0;
        for (const auto &sg : segs) {
            if (v[sg.second].t - v[sg.first].t < 3.0) {
                continue;       // a glitch of the altitude estimate on the ground, not a flight
            }
            no++;
            // takeoff: last sample on the ground (≤0.5 m) before leaving it; landing: first one after
            int to = sg.first;
            for (int i = sg.first - 1; i >= 0 && v[sg.first].t - v[i].t < 60.0; i--) {
                if (!v[i].armed) {
                    break;
                }
                to = i;
                if (!std::isnan(v[i].alt) && v[i].alt <= 0.5) {
                    break;
                }
            }
            int ld = sg.second;
            bool landed = false;
            for (int i = sg.second + 1; i < v.size() && v[i].t - v[sg.second].t < 120.0; i++) {
                ld = i;
                if (!v[i].armed || (!std::isnan(v[i].alt) && v[i].alt <= 0.5)) {
                    landed = true;
                    break;
                }
            }
            // a disarm sample may not have a fresh position: use the last armed one for the coordinates
            auto validNear = [&](int i, int dir) {
                for (int k = i; k >= 0 && k < v.size() && std::abs(v[k].t - v[i].t) < 10.0; k += dir) {
                    if (validLL(v[k])) {
                        return k;
                    }
                }
                return -1;
            };
            const int toLL = validNear(to, +1), ldLL = validNear(ld, -1);
            double dist = 0, maxAlt = kNaN, maxGs = kNaN, minV = kNaN;
            int minSats = -1, lostN = 0;
            QStringList modes;
            QList<int> wpIdx;
            int prevLL = -1;
            for (int i = to; i <= ld; i++) {
                const S &s = v[i];
                if (validLL(s)) {
                    if (prevLL >= 0) {
                        const double d = hav(v[prevLL].lat, v[prevLL].lon, s.lat, s.lon);
                        const double dt = std::max(0.5, s.t - v[prevLL].t);
                        const double gs = std::isnan(s.gs) ? 0 : s.gs;
                        if (d <= std::max(20.0, (gs + 5.0) * dt * 2.0)) {
                            dist += d;      // a GPS jump is not distance flown
                        }
                    }
                    prevLL = i;
                }
                if (!std::isnan(s.alt) && (std::isnan(maxAlt) || s.alt > maxAlt)) maxAlt = s.alt;
                if (!std::isnan(s.gs) && (std::isnan(maxGs) || s.gs > maxGs)) maxGs = s.gs;
                if (!std::isnan(s.volt) && s.volt > 0.5 && (std::isnan(minV) || s.volt < minV)) minV = s.volt;
                if (s.sats >= 0 && (minSats < 0 || s.sats < minSats)) minSats = s.sats;
                if (i > to && s.lost && !v[i - 1].lost) lostN++;
                if (!s.mode.isEmpty() && (modes.isEmpty() || modes.last() != s.mode)) {
                    modes << s.mode;
                }
                // mission waypoint reached: the vehicle's current mission item moved on while in the air
                if (i > to && s.wp >= 0 && v[i - 1].wp >= 0 && s.wp > v[i - 1].wp && s.armed && !std::isnan(s.alt) && s.alt > 1.0) {
                    wpIdx << i;
                }
            }
            QStringList modeList;       // in order of first use, at most 6
            for (const QString &m : modes) {
                if (!modeList.contains(m)) {
                    modeList << m;
                }
            }
            if (modeList.size() > 6) {
                modeList = modeList.mid(0, 6);
                modeList << QStringLiteral("…");
            }
            const QDateTime tTo = t0.addMSecs(qint64(v[to].t * 1000.0)), tLd = t0.addMSecs(qint64(v[ld].t * 1000.0));
            QVariantMap r;
            r[QStringLiteral("year")] = tTo.toString(QStringLiteral("yyyy"));
            r[QStringLiteral("date")] = tTo.toString(QStringLiteral("yyyyMMdd"));
            r[QStringLiteral("site")] = toLL >= 0 ? siteNear(v[toLL].lat, v[toLL].lon) : QString();
            const auto ty = typeOf(vm.value(QStringLiteral("mavType"), -1).toInt(), vm.value(QStringLiteral("type")).toString());
            r[QStringLiteral("vtype")] = ty.first;
            r[QStringLiteral("vform")] = ty.second;
            r[QStringLiteral("approval")] = QStringLiteral("해당없음");
            r[QStringLiteral("photo")] = QStringLiteral("해당없음");
            r[QStringLiteral("special")] = QStringLiteral("해당없음");
            r[QStringLiteral("toTime")] = hms(tTo);
            r[QStringLiteral("ldTime")] = hms(tLd);
            if (toLL >= 0) {
                r[QStringLiteral("toLat")] = QString::number(v[toLL].lat, 'f', 7);
                r[QStringLiteral("toLon")] = QString::number(v[toLL].lon, 'f', 7);
            }
            if (ldLL >= 0) {
                r[QStringLiteral("ldLat")] = QString::number(v[ldLL].lat, 'f', 7);
                r[QStringLiteral("ldLon")] = QString::number(v[ldLL].lon, 'f', 7);
            }
            if (prevLL >= 0) {
                r[QStringLiteral("dist")] = QString::number(qRound(dist));
            }
            if (!std::isnan(maxAlt)) r[QStringLiteral("maxAlt")] = QString::number(maxAlt, 'f', 1);
            for (int w = 0; w < 2 && w < wpIdx.size(); w++) {
                const S &s = v[wpIdx[w]];
                const QString p = w == 0 ? QStringLiteral("wp1") : QStringLiteral("wp2");
                r[p + QStringLiteral("Time")] = hms(t0.addMSecs(qint64(s.t * 1000.0)));
                if (validLL(s)) {
                    r[p + QStringLiteral("Lat")] = QString::number(s.lat, 'f', 7);
                    r[p + QStringLiteral("Lon")] = QString::number(s.lon, 'f', 7);
                }
            }
            r[QStringLiteral("sysid")] = sysid;
            r[QStringLiteral("flightTime")] = mmss(v[ld].t - v[to].t);
            if (!std::isnan(maxGs)) r[QStringLiteral("maxSpeed")] = QString::number(maxGs, 'f', 1);
            const double p0 = v[to].pct, p1 = v[ld].pct;
            if (!std::isnan(p0) || !std::isnan(p1)) {
                r[QStringLiteral("batt")] = QStringLiteral("%1→%2").arg(std::isnan(p0) ? QStringLiteral("—") : QString::number(qRound(p0)),
                                                                        std::isnan(p1) ? QStringLiteral("—") : QString::number(qRound(p1)));
            }
            if (!std::isnan(minV)) r[QStringLiteral("minVolt")] = QString::number(minV, 'f', 2);
            if (minSats >= 0) r[QStringLiteral("minSats")] = minSats;
            r[QStringLiteral("linkLost")] = lostN;
            r[QStringLiteral("modes")] = modeList.join(QStringLiteral(" → "));
            // result: only what the record shows
            QStringList res;
            res << (landed ? QStringLiteral("이륙 후 정상 착륙") : QStringLiteral("이륙 (기록 종료 시점까지 착륙 확인 안 됨)"));
            if (!wpIdx.isEmpty()) {
                res << QStringLiteral("임무 경유지 도달 %1회").arg(wpIdx.size());
            }
            if (lostN > 0) {
                res << QStringLiteral("GCS 통신두절 %1회").arg(lostN);
            }
            r[QStringLiteral("result")] = res.join(QStringLiteral(", "));
            QString fw;
            if (fcFor1) {
                const int worst = fc.value(QStringLiteral("worst")).toInt();
                r[QStringLiteral("fcJudge")] = worst >= 2 ? QStringLiteral("문제") : worst == 1 ? QStringLiteral("주의") : QStringLiteral("정상");
                QStringList notes;
                for (const QVariant &x : fc.value(QStringLiteral("findings")).toList()) {
                    const QVariantMap m = x.toMap();
                    if (m.value(QStringLiteral("level")).toInt() >= 1) {
                        notes << m.value(QStringLiteral("title")).toString();
                    }
                }
                QString n = notes.join(QStringLiteral("; "));
                if (n.isEmpty()) {
                    n = QStringLiteral("특이사항 없음");
                }
                r[QStringLiteral("fcNote")] = QStringLiteral("%1 (%2)").arg(n, fc.value(QStringLiteral("file")).toString());
                fw = fc.value(QStringLiteral("firmware")).toString();
            }
            if (fw.isEmpty() && !vm.isEmpty()) {
                const QString ver = vm.value(QStringLiteral("fwVersion")).toString();
                fw = QStringLiteral("%1 %2").arg(vm.value(QStringLiteral("firmware")).toString(), ver == QLatin1String("0.0.0") ? QString()
                                                                                                                                 : ver).trimmed();
            }
            r[QStringLiteral("firmware")] = fw;
            r[QStringLiteral("key")] = QStringLiteral("%1-D%2-%3").arg(stamp).arg(sysid).arg(no);
            r[QStringLiteral("note")] = kind == QLatin1String("demo") ? QStringLiteral("데모 데이터 (실비행 아님)")
                                      : kind == QLatin1String("sim") ? QStringLiteral("시뮬레이션 (SITL, 실비행 아님)") : QString();
            r[QStringLiteral("include")] = kind != QLatin1String("demo") && kind != QLatin1String("sim");
            r[QStringLiteral("kind")] = kind;
            r[QStringLiteral("stamp")] = stamp;
            r[QStringLiteral("flightNo")] = no;
            r[QStringLiteral("takeoffT")] = v[to].t;
            r[QStringLiteral("landingT")] = v[ld].t;
            r[QStringLiteral("duration")] = v[ld].t - v[to].t;
            r[QStringLiteral("landed")] = landed;
            r[QStringLiteral("wpCount")] = wpIdx.size();
            out << r;
        }
    }
    return out;
}

QVariantMap MLLedger::existingKeys(const QString &path)
{
    QVariantMap out;
    if (!QFileInfo::exists(path)) {
        return out;
    }
    const Book b = openBook(path);
    if (!b.error.isEmpty()) {
        return out;
    }
    Sheet sh;
    if (!splitSheet(QString::fromUtf8(b.data.value(b.sheetPath)), b.sst, sh)) {
        return out;
    }
    const int kc = kKeys.indexOf(QStringLiteral("key"));
    for (const Row &r : sh.rows) {
        if (r.r >= kFirstDataRow && r.cells.contains(kc) && !r.cells[kc].value.isEmpty()) {
            QVariantMap m;
            for (auto it = r.cells.cbegin(); it != r.cells.cend(); ++it) {
                if (it.key() < kKeys.size() && !it.value().value.isEmpty()) {
                    m[kKeys[it.key()]] = it.value().value;
                }
            }
            m[QStringLiteral("_row")] = r.r;
            out[r.cells[kc].value] = m;
        }
    }
    return out;
}

QVariantMap MLLedger::write(const QString &path, const QVariantList &rowsIn)
{
    QVariantMap res;
    res[QStringLiteral("ok")] = false;
    res[QStringLiteral("path")] = path;
    auto fail = [&](const QString &e) {
        res[QStringLiteral("error")] = e;
        return res;
    };
    if (path.isEmpty()) {
        return fail(tr("기록부 파일 위치가 없습니다"));
    }
    if (!QFileInfo::exists(path)) {
        QDir().mkpath(QFileInfo(path).absolutePath());
        if (!QFile::copy(QStringLiteral(":/MobilityLab/ledger/flight_ledger_template.xlsx"), path)) {
            return fail(tr("기록부 파일을 만들 수 없습니다: %1").arg(path));
        }
        QFile::setPermissions(path, QFile::ReadOwner | QFile::WriteOwner | QFile::ReadUser | QFile::WriteUser | QFile::ReadGroup | QFile::ReadOther);
        res[QStringLiteral("created")] = true;
    }
    {
        // Excel keeps the file open with a write lock on Windows; check before doing anything
        QFile probe(path);
        if (!probe.open(QIODevice::ReadWrite)) {
            return fail(tr("기록부 파일에 쓸 수 없습니다. 엑셀에서 열려 있으면 닫고 다시 저장하세요. (%1)").arg(probe.errorString()));
        }
    }
    Book b = openBook(path);
    if (!b.error.isEmpty()) {
        return fail(b.error);
    }
    Sheet sh;
    if (!splitSheet(QString::fromUtf8(b.data.value(b.sheetPath)), b.sst, sh)) {
        return fail(tr("기록부 시트 형식을 읽지 못했습니다"));
    }
    const int kc = kKeys.indexOf(QStringLiteral("key"));
    // style source: the last row at/after the first data row; the template's empty row 4 when there is no data
    auto styleSource = [&]() -> int {
        int best = -1;
        for (int i = 0; i < sh.rows.size(); i++) {
            if (sh.rows[i].r >= kFirstDataRow && (best < 0 || sh.rows[i].r > sh.rows[best].r)) {
                best = i;
            }
        }
        return best;
    };
    int added = 0, updated = 0;
    for (const QVariant &x : rowsIn) {
        const QVariantMap m = x.toMap();
        const QString key = m.value(QStringLiteral("key")).toString();
        int idx = -1;
        for (int i = 0; i < sh.rows.size() && !key.isEmpty(); i++) {
            if (sh.rows[i].r >= kFirstDataRow && sh.rows[i].cells.value(kc).value == key) {
                idx = i;
                break;
            }
        }
        int targetR = 0;
        Row base;
        if (idx >= 0) {
            base = sh.rows[idx];
            targetR = base.r;
            updated++;
        } else {
            // an empty data row (the template's style row, or one the user cleared) is reused first
            for (int i = 0; i < sh.rows.size(); i++) {
                if (sh.rows[i].r >= kFirstDataRow && !sh.rows[i].hasValue()) {
                    if (idx < 0 || sh.rows[i].r < sh.rows[idx].r) {
                        idx = i;
                    }
                }
            }
            if (idx >= 0) {
                base = sh.rows[idx];
                targetR = base.r;
            } else {
                const int src = styleSource();
                int maxR = kFirstDataRow - 1;
                for (const Row &r : sh.rows) {
                    maxR = std::max(maxR, r.r);
                }
                targetR = maxR + 1;
                if (src >= 0) {
                    base = sh.rows[src];
                    base.open = rowOpen(base.open, targetR);
                }
            }
            added++;
        }
        Row nr;
        nr.r = targetR;
        nr.open = rowOpen(base.open, targetR);
        QStringList cells;
        const int lastCol = std::max(int(kKeys.size()) - 1, base.cells.isEmpty() ? 0 : base.cells.lastKey());
        for (int c = 0; c <= lastCol; c++) {
            const bool isBase = idx >= 0 && base.r == targetR;     // existing row: keep what is there unless replaced
            const Cell old = base.cells.value(c);
            if (c < kKeys.size() && m.contains(kKeys[c]) && !m.value(kKeys[c]).toString().isEmpty()) {
                const QString xml = cellXml(c, targetR, old.style, m.value(kKeys[c]), kNumeric.contains(kKeys[c]));
                cells << xml;
                nr.cells[c] = Cell{xml, old.style, m.value(kKeys[c]).toString()};
            } else if (isBase && !old.xml.isEmpty()) {
                cells << old.xml;
                nr.cells[c] = old;
            } else if (!old.style.isEmpty()) {
                const QString xml = QStringLiteral("<c r=\"%1%2\" s=\"%3\"/>").arg(colName(c)).arg(targetR).arg(old.style);
                cells << xml;
                nr.cells[c] = Cell{xml, old.style, QString()};
            }
        }
        // drop row-level spans (they would be stale); keep height/style attributes
        static const QRegularExpression reSpans(QStringLiteral("\\sspans=\"[^\"]*\""));
        nr.open.remove(reSpans);
        const QString xml = nr.open + cells.join(QString()) + QStringLiteral("</row>");
        bool replaced = false;
        for (int i = 0; i < sh.rows.size(); i++) {
            if (sh.rows[i].r == targetR) {
                sh.rows[i] = nr;
                sh.rowXml[i] = xml;
                replaced = true;
                break;
            }
        }
        if (!replaced) {
            sh.rows << nr;
            sh.rowXml << xml;
        }
    }
    // rows in ascending order
    QList<int> order(sh.rows.size());
    std::iota(order.begin(), order.end(), 0);
    std::sort(order.begin(), order.end(), [&](int a, int c) { return sh.rows[a].r < sh.rows[c].r; });
    QString body;
    int maxR = 1;
    for (int i : order) {
        body += sh.rowXml[i];
        maxR = std::max(maxR, sh.rows[i].r);
    }
    QString xml = sh.head + body + sh.tail;
    static const QRegularExpression reDim(QStringLiteral("<dimension ref=\"[^\"]*\"/>"));
    xml.replace(reDim, QStringLiteral("<dimension ref=\"A1:%1%2\"/>").arg(colName(int(kKeys.size()) - 1)).arg(maxR));
    b.data[b.sheetPath] = xml.toUtf8();

    // write: new package through QSaveFile (renamed over the original only when complete)
    const QString bak = path + QStringLiteral(".bak");
    QFile::remove(bak);
    const bool haveBak = QFile::copy(path, bak);
    const QByteArray pkg = writeZip(b.entries, b.data);
    QSaveFile out(path);
    if (!out.open(QIODevice::WriteOnly) || out.write(pkg) != pkg.size()) {
        out.cancelWriting();
        return fail(tr("기록부 파일에 쓸 수 없습니다: %1").arg(out.errorString()));
    }
    if (!out.commit()) {
        return fail(tr("기록부 파일을 바꾸지 못했습니다. 엑셀에서 열려 있으면 닫고 다시 저장하세요. (%1)").arg(out.errorString()));
    }
    res[QStringLiteral("ok")] = true;
    res[QStringLiteral("added")] = added;
    res[QStringLiteral("updated")] = updated;
    res[QStringLiteral("backup")] = haveBak ? bak : QString();
    return res;
}
