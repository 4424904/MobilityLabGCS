#include "MLPlanEdit.h"

#include "MissionController.h"

#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QLoggingCategory>
#include <QtGui/QClipboard>
#include <QtGui/QGuiApplication>

Q_LOGGING_CATEGORY(MLPlanEditLog, "MobilityLab.PlanEdit")

MLPlanEdit::MLPlanEdit(QObject *parent)
    : QObject(parent)
{
    _timer.setInterval(500);
    connect(&_timer, &QTimer::timeout, this, &MLPlanEdit::_poll);
}

void MLPlanEdit::attach(QObject *missionController)
{
    auto *mc = qobject_cast<MissionController *>(missionController);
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

void MLPlanEdit::_poll()
{
    if (!_mc || _restoring) {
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
}

void MLPlanEdit::checkpoint()
{
    _poll();
}

bool MLPlanEdit::_restore(int pos)
{
    if (!_mc || pos < 0 || pos >= _stack.size()) {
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
