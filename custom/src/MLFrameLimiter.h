#pragma once

#include <QtCore/QElapsedTimer>
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QTimer>

class QQuickWindow;

// v1.3.36 screen refresh limit for the main window.
// Telemetry changes something on screen with every message (up to 50 per second per vehicle), and every
// change redraws the whole window. A GCS does not need more than ~30 redraws a second for that, and on a
// PC without a graphics driver (software rendering) each redraw costs a full CPU frame, so there 12 is
// plenty. Mouse, touch and keyboard lift the limit for a moment so dragging the map stays smooth.
// Only the cadence of drawing changes: telemetry, alerts, voice, logging and commands are not delayed.
class MLFrameLimiter : public QObject
{
    Q_OBJECT
    Q_PROPERTY(int  maxFps   READ maxFps   WRITE setMaxFps NOTIFY maxFpsChanged)    // 0 = no limit
    Q_PROPERTY(bool software READ software NOTIFY softwareChanged)                 // CPU rendering detected

public:
    explicit MLFrameLimiter(QObject *parent = nullptr);

    int  maxFps()   const { return _maxFps; }
    void setMaxFps(int fps);
    bool software() const { return _software; }

    Q_INVOKABLE void attach(QObject *window);

signals:
    void maxFpsChanged();
    void softwareChanged();

protected:
    bool eventFilter(QObject *watched, QEvent *event) override;

private:
    void _detect();

    QPointer<QQuickWindow> _window;
    QElapsedTimer          _sinceFrame;
    QElapsedTimer          _sinceInput;
    QTimer                 _deferred;
    int                    _maxFps   = 0;
    bool                   _software = false;
};
