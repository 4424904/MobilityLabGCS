#pragma once
// Mission-editor helpers for the Plan view (v1.3): undo / redo and clipboard.
// Works on QGC's own MissionController (no separate mission model): the plan is snapshotted with
// MissionController::save() whenever it changed (checked twice a second while the Plan view is open)
// and restored with MissionController::load(). Nothing here talks to a vehicle — a restored plan is
// marked "changed", and reaches a vehicle only through QGC's normal Upload.
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QTimer>
#include <QtCore/QVector>

class MissionController;

class MLPlanEdit : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool canUndo READ canUndo NOTIFY stackChanged)
    Q_PROPERTY(bool canRedo READ canRedo NOTIFY stackChanged)
    Q_PROPERTY(int  depth   READ depth   NOTIFY stackChanged)
public:
    explicit MLPlanEdit(QObject *parent = nullptr);

    /// start / stop following a mission controller (Plan view shown / hidden)
    Q_INVOKABLE void attach(QObject *missionController);
    Q_INVOKABLE void detach();
    /// take a snapshot now (before a menu action, so it becomes one undo step)
    Q_INVOKABLE void checkpoint();
    Q_INVOKABLE bool undo();
    Q_INVOKABLE bool redo();
    Q_INVOKABLE void clearHistory();
    Q_INVOKABLE void copyText(const QString &text);

    bool canUndo() const { return _pos > 0; }
    bool canRedo() const { return _pos >= 0 && _pos < _stack.size() - 1; }
    int depth() const { return _stack.size(); }

signals:
    void stackChanged();
    void restored(bool undo);

private:
    void _poll();
    QByteArray _snap() const;
    bool _restore(int pos);

    QPointer<MissionController> _mc;
    QTimer _timer;
    QVector<QByteArray> _stack;
    int _pos = -1;
    bool _restoring = false;
    static constexpr int kMax = 60;
};
