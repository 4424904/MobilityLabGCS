#pragma once

#include <QtCore/QString>
#include <QtCore/QVariantList>
#include <QtCore/QVariantMap>

// v1.3.14: 비행로그기록부 (flight ledger, .xlsx) — one row per vehicle per flight (takeoff → landing),
// appended to one workbook that keeps growing. Rows are built only from what the GCS recorded
// (track.csv / events / meta.json) and, when attached, the FC log analysis (fclog.json). Nothing is
// invented: a value that was not recorded stays empty.
//
// The workbook is written without any spreadsheet library: the .xlsx (zip) is read with QZipReader,
// the ledger sheet's <sheetData> is edited as text, and the package is written back with QZipWriter
// through QSaveFile (a failed or locked write never damages the existing file; the previous file is
// kept as <name>.bak). Rows are matched by 기록번호 (record stamp - vehicle - flight number), so saving the
// same flight again updates its row instead of adding a duplicate.
class MLLedger
{
public:
    // Column keys in sheet order (A = 0). Must match tools/ledger/make_template.py.
    static const QStringList &keys();

    // Flights found in one record folder. Each row: the keys above plus
    //   include (bool, default true for real-aircraft records), kind, stamp, flightNo, takeoffT, landingT,
    //   duration (s), landed (bool), wpCount
    static QVariantList draft(const QString &recordDir);

    // Append / update rows (maps keyed by keys()). Creates the workbook from the built-in template when it
    // does not exist. Returns ok, error, path, added, updated, backup.
    static QVariantMap write(const QString &path, const QVariantList &rows);

    // Rows already in the workbook: 기록번호 → {column key: text, _row: sheet row}
    static QVariantMap existingKeys(const QString &path);
};
