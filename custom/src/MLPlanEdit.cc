#include "MLPlanEdit.h"

#include "MissionController.h"
#include "PlanMasterController.h"
#include "AppSettings.h"
#include "SettingsManager.h"

#include <QtCore/QDateTime>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QJsonArray>
#include <QtCore/QJsonDocument>
#include <QtCore/QSaveFile>
#include <QtCore/QStandardPaths>
#include <QtCore/QJsonObject>
#include <QtCore/QLoggingCategory>
#include <QtGui/QClipboard>
#include <QtGui/QGuiApplication>

Q_LOGGING_CATEGORY(MLPlanEditLog, "MobilityLab.PlanEdit")

MLPlanEdit::MLPlanEdit(QObject *parent)
    : QObject(parent)
{
    _timer.setInterval(700);
    connect(&_timer, &QTimer::timeout, this, &MLPlanEdit::_poll);
    _autosaveTimer.setSingleShot(true);
    _autosaveTimer.setInterval(3000);
    connect(&_autosaveTimer, &QTimer::timeout, this, &MLPlanEdit::_writeAutosave);
}

namespace {
QString autosaveDir()
{
    if (qEnvironmentVariableIsSet("MLGCS_PORTABLE_DIR")) {
        return QDir(qEnvironmentVariable("MLGCS_PORTABLE_DIR")).filePath(QStringLiteral("data/Autosave"));
    }
    return QDir(QStandardPaths::writableLocation(QStandardPaths::AppDataLocation)).filePath(QStringLiteral("Autosave"));
}
}

QString MLPlanEdit::autosavePath() const
{
    return QDir(autosaveDir()).filePath(QStringLiteral("plan-autosave.plan"));
}

bool MLPlanEdit::autosaveAvailable() const
{
    return QFileInfo::exists(autosavePath()) && autosaveItems() > 0;
}

QString MLPlanEdit::autosaveTime() const
{
    const QFileInfo fi(autosavePath());
    return fi.exists() ? fi.lastModified().toString(QStringLiteral("yyyy-MM-dd HH:mm:ss")) : QString();
}

int MLPlanEdit::autosaveItems() const
{
    QFile f(autosavePath());
    if (!f.open(QIODevice::ReadOnly)) {
        return 0;
    }
    const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
    return o.value(QStringLiteral("mission")).toObject().value(QStringLiteral("items")).toArray().size();
}

bool MLPlanEdit::_busy() const
{
    // never touch the plan while QGC is sending it to / reading it from a vehicle
    return (_pmc && _pmc->syncInProgress()) || _restoring;
}

void MLPlanEdit::_writeAutosave()
{
    if (!_pmc || !_mc || _busy()) {
        return;
    }
    // only a plan with at least one mission item (an emptied plan does not overwrite the last real one)
    if (_mc->visualItems() == nullptr || _mc->visualItems()->count() < 2) {
        return;
    }
    QDir().mkpath(autosaveDir());
    QSaveFile f(autosavePath());
    if (!f.open(QIODevice::WriteOnly)) {
        return;
    }
    f.write(_pmc->saveToJson().toJson(QJsonDocument::Indented));
    if (f.commit()) {
        qCWarning(MLPlanEditLog).noquote() << "MLPLAN autosave" << _mc->visualItems()->count() << "items";
        emit autosaveChanged();
    }
}

QString MLPlanEdit::restoreCopy()
{
    if (!autosaveAvailable()) {
        return QString();
    }
    QString dir = SettingsManager::instance()->appSettings()->missionSavePath();
    if (dir.isEmpty() || !QDir().mkpath(dir)) {
        dir = autosaveDir();
    }
    const QString dst = QDir(dir).filePath(tr("복구된 미션 %1.plan").arg(QDateTime::currentDateTime().toString(QStringLiteral("yyyyMMdd-HHmmss"))));
    if (!QFile::copy(autosavePath(), dst)) {
        return QString();
    }
    qCWarning(MLPlanEditLog).noquote() << "MLPLAN restore copy" << dst;
    return dst;
}

void MLPlanEdit::discardAutosave()
{
    QFile::remove(autosavePath());
    emit autosaveChanged();
}

void MLPlanEdit::attach(QObject *missionController, QObject *planMasterController)
{
    auto *mc = qobject_cast<MissionController *>(missionController);
    if (auto *pmc = qobject_cast<PlanMasterController *>(planMasterController)) {
        _pmc = pmc;
    }
    if (mc == _mc && _timer.isActive()) {
        return;
    }
    if (mc != _mc) {
        _mc = mc;
        _stack.clear();
        _pos = -1;
        emit stackChanged();
    }
    if (_mc) {
        _poll();
        _timer.start();
    }
}

void MLPlanEdit::detach()
{
    _timer.stop();
    if (_autosaveTimer.isActive()) {
        _autosaveTimer.stop();
        _writeAutosave();              // leaving the Plan view: keep the latest state now
    }
}

QByteArray MLPlanEdit::_snap() const
{
    if (!_mc) {
        return {};
    }
    QJsonObject o;
    _mc->save(o);
    return QJsonDocument(o).toJson(QJsonDocument::Compact);
}

void MLPlanEdit::setHold(bool hold)
{
    _hold = hold;
    if (!hold) {
        _poll();       // the state after the drag: one step
    }
}

void MLPlanEdit::_poll()
{
    if (!_mc || _busy() || _hold) {
        return;
    }
    const QByteArray s = _snap();
    if (s.isEmpty() || (_pos >= 0 && _stack[_pos] == s)) {
        return;
    }
    // a new state: drop the redo branch, push, keep the last kMax
    if (_pos < _stack.size() - 1) {
        _stack.resize(_pos + 1);
    }
    _stack.append(s);
    if (_stack.size() > kMax) {
        _stack.removeFirst();
    }
    _pos = _stack.size() - 1;
    emit stackChanged();
    if (_stack.size() > 1) {
        _autosaveTimer.start();        // a real change (not the first look at the plan)
    }
}

void MLPlanEdit::checkpoint()
{
    _poll();
}

bool MLPlanEdit::_restore(int pos)
{
    if (!_mc || pos < 0 || pos >= _stack.size() || _busy()) {
        return false;
    }
    _restoring = true;
    QString err;
    const QJsonObject o = QJsonDocument::fromJson(_stack[pos]).object();
    const bool ok = _mc->load(o, err);
    if (ok) {
        _mc->setDirty(true);           // restored plan still needs Save / Upload
        _pos = pos;
        _stack[pos] = _snap();         // as the controller writes it back, so the next poll sees no change
        _autosaveTimer.start();
    } else {
        qCWarning(MLPlanEditLog) << "restore failed" << err;
    }
    _restoring = false;
    emit stackChanged();
    return ok;
}

bool MLPlanEdit::undo()
{
    _poll();                            // an edit made since the last poll is a step of its own
    if (!canUndo()) {
        return false;
    }
    const bool ok = _restore(_pos - 1);
    if (ok) {
        qCWarning(MLPlanEditLog).noquote() << "MLPLAN undo" << _pos << "/" << _stack.size();
        emit restored(true);
    }
    return ok;
}

bool MLPlanEdit::redo()
{
    if (!canRedo()) {
        return false;
    }
    const bool ok = _restore(_pos + 1);
    if (ok) {
        qCWarning(MLPlanEditLog).noquote() << "MLPLAN redo" << _pos << "/" << _stack.size();
        emit restored(false);
    }
    return ok;
}

void MLPlanEdit::clearHistory()
{
    _stack.clear();
    _pos = -1;
    _poll();
}

void MLPlanEdit::copyText(const QString &text)
{
    if (QClipboard *c = QGuiApplication::clipboard()) {
        c->setText(text);
    }
}
