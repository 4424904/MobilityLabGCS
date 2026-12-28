#pragma once
// Mission-editor helpers for the Plan view: undo / redo, clipboard and (v1.3.1) autosave.
// Works on QGC's own MissionController (no separate mission model): the plan is snapshotted with
// MissionController::save() whenever it changed (checked every 0.7 s while the Plan view is open, never
// while the plan is being sent to / read from a vehicle) and restored with MissionController::load().
// Nothing here talks to a vehicle — a restored plan is marked "changed", and reaches a vehicle only
// through QGC's normal Upload.
// Autosave: the plan being written is kept in <AppData>/Autosave/plan-autosave.plan (QGC plan format) a
// few seconds after each change, so it can be restored after a crash or power loss.
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QTimer>
#include <QtCore/QVector>

class MissionController;
class PlanMasterController;

class MLPlanEdit : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool canUndo READ canUndo NOTIFY stackChanged)
    Q_PROPERTY(bool canRedo READ canRedo NOTIFY stackChanged)
    Q_PROPERTY(int  depth   READ depth   NOTIFY stackChanged)
    Q_PROPERTY(bool    autosaveAvailable READ autosaveAvailable NOTIFY autosaveChanged)
    Q_PROPERTY(QString autosaveTime      READ autosaveTime      NOTIFY autosaveChanged)
    Q_PROPERTY(int     autosaveItems     READ autosaveItems     NOTIFY autosaveChanged)
    Q_PROPERTY(QString autosavePath      READ autosavePath      CONSTANT)
public:
    explicit MLPlanEdit(QObject *parent = nullptr);

    /// start / stop following a mission controller (Plan view shown / hidden); the plan master
    /// controller is needed for the autosave (whole plan: mission, fence, rally points)
    Q_INVOKABLE void attach(QObject *missionController, QObject *planMasterController = nullptr);
    Q_INVOKABLE void detach();
    /// take a snapshot now (before a menu action, so it becomes one undo step)
    Q_INVOKABLE void checkpoint();
    /// v1.3.37 while a drag runs (전체 이동): no snapshots in between, so the whole drag is one undo step
    Q_INVOKABLE void setHold(bool hold);
    Q_INVOKABLE bool undo();
    Q_INVOKABLE bool redo();
    Q_INVOKABLE void clearHistory();
    Q_INVOKABLE void copyText(const QString &text);
    /// copy of the autosaved plan in the mission folder ("복구된 미션 …"), for PlanMasterController::loadFromFile;
    /// empty if there is none
    Q_INVOKABLE QString restoreCopy();
    Q_INVOKABLE void discardAutosave();

    bool canUndo() const { return _pos > 0; }
    bool canRedo() const { return _pos >= 0 && _pos < _stack.size() - 1; }
    int depth() const { return _stack.size(); }
    bool autosaveAvailable() const;
    QString autosaveTime() const;
    int autosaveItems() const;
    QString autosavePath() const;

signals:
    void stackChanged();
    void restored(bool undo);
    void autosaveChanged();

private:
    void _poll();
    QByteArray _snap() const;
    bool _restore(int pos);
    bool _busy() const;
    void _writeAutosave();

    QPointer<MissionController> _mc;
    QPointer<PlanMasterController> _pmc;
    QTimer _timer;
    QTimer _autosaveTimer;
    QVector<QByteArray> _stack;
    int _pos = -1;
    bool _restoring = false;
    bool _hold = false;
    static constexpr int kMax = 60;
};
