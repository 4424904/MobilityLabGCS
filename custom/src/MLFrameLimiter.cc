#include "MLFrameLimiter.h"

#include <QtCore/QEvent>
#include <QtQuick/QQuickWindow>
#include <QtQuick/QSGRendererInterface>
#include <rhi/qrhi.h>

namespace {
constexpr int kInputGraceMs = 700;     // after input, draw at full rate for this long
}

MLFrameLimiter::MLFrameLimiter(QObject *parent)
    : QObject(parent)
{
    _deferred.setSingleShot(true);
    _deferred.setTimerType(Qt::PreciseTimer);
    connect(&_deferred, &QTimer::timeout, this, [this]() {
        if (_window) {
            _window->requestUpdate();
        }
    });
    _sinceFrame.start();
    _sinceInput.start();
}

void MLFrameLimiter::setMaxFps(int fps)
{
    fps = qBound(0, fps, 240);
    if (fps == _maxFps) {
        return;
    }
    _maxFps = fps;
    emit maxFpsChanged();
    if (_maxFps == 0 && _deferred.isActive()) {
        _deferred.stop();
        if (_window) {
            _window->requestUpdate();
        }
    }
}

void MLFrameLimiter::attach(QObject *window)
{
    QQuickWindow *w = qobject_cast<QQuickWindow *>(window);
    if (!w || w == _window) {
        return;
    }
    if (_window) {
        _window->removeEventFilter(this);
    }
    _window = w;
    _window->installEventFilter(this);
    if (_window->rhi()) {
        _detect();
    } else {
        connect(_window, &QQuickWindow::sceneGraphInitialized, this, &MLFrameLimiter::_detect, Qt::QueuedConnection);
    }
}

void MLFrameLimiter::_detect()
{
    bool sw = false;
    if (_window) {
        if (QQuickWindow::graphicsApi() == QSGRendererInterface::Software) {
            sw = true;
        } else if (QRhi *rhi = _window->rhi()) {
            const QRhiDriverInfo info = rhi->driverInfo();
            const QByteArray name = info.deviceName.toLower();
            sw = info.deviceType == QRhiDriverInfo::CpuDevice || name.contains("llvmpipe") || name.contains("softpipe")
                 || name.contains("swiftshader") || name.contains("basic render") || name.contains("warp");
        }
    }
    if (sw != _software) {
        _software = sw;
        emit softwareChanged();
    }
}

bool MLFrameLimiter::eventFilter(QObject *watched, QEvent *event)
{
    switch (event->type()) {
    case QEvent::MouseButtonPress:
    case QEvent::MouseButtonRelease:
    case QEvent::MouseMove:
    case QEvent::Wheel:
    case QEvent::TouchBegin:
    case QEvent::TouchUpdate:
    case QEvent::KeyPress:
        _sinceInput.restart();
        break;
    case QEvent::UpdateRequest:
        if (watched == _window && _maxFps > 0 && _sinceInput.elapsed() > kInputGraceMs) {
            const qint64 minMs = 1000 / _maxFps;
            const qint64 since = _sinceFrame.elapsed();
            if (since < minMs) {
                // too soon: draw this change a little later instead (one pending redraw, never dropped)
                if (!_deferred.isActive()) {
                    _deferred.start(int(minMs - since));
                }
                return true;
            }
        }
        _sinceFrame.restart();
        break;
    default:
        break;
    }
    return QObject::eventFilter(watched, event);
}
