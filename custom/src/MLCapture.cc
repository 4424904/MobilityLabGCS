#include "MLCapture.h"

#include <QtCore/QDateTime>
#include <QtCore/QDir>
#include <QtCore/QFile>
#include <QtCore/QFileInfo>
#include <QtCore/QTimer>
#include <QtCore/QDebug>
#include <QtCore/QList>
#include <QtCore/QStandardPaths>
#include <QtCore/QUrl>
#include <QtGui/QClipboard>
#include <QtGui/QDesktopServices>
#include <QtGui/QGuiApplication>
#include <QtGui/QImage>
#include <QtMultimedia/QMediaCaptureSession>
#include <QtMultimedia/QMediaFormat>
#include <QtMultimedia/QMediaRecorder>
#include <QtMultimedia/QVideoFrame>
#include <QtMultimedia/QVideoFrameInput>
#include <QtQuick/QQuickWindow>

namespace {
// encode at most this wide: a HiDPI laptop window (2880 px) would cost a lot to encode for little gain
constexpr int kMaxVideoWidth = 1920;
}

MLCapture::MLCapture(QObject *parent)
    : QObject(parent)
{
    _frameTimer.setTimerType(Qt::PreciseTimer);
    connect(&_frameTimer, &QTimer::timeout, this, &MLCapture::_grabFrame);
    _secTimer.setInterval(1000);
    connect(&_secTimer, &QTimer::timeout, this, &MLCapture::elapsedChanged);
}

MLCapture::~MLCapture()
{
    if (_recorder) {
        _recorder->stop();
    }
}

QString MLCapture::folder() const
{
    if (qEnvironmentVariableIsSet("MLGCS_PORTABLE_DIR")) {
        return QDir(qEnvironmentVariable("MLGCS_PORTABLE_DIR")).filePath(QStringLiteral("data/Captures"));
    }
    return QDir(QStandardPaths::writableLocation(QStandardPaths::DocumentsLocation)).filePath(QStringLiteral("MobilityLab/Captures"));
}

void MLCapture::setFps(int fps)
{
    fps = qBound(5, fps, 30);
    if (fps == _fps) {
        return;
    }
    _fps = fps;
    emit fpsChanged();
}

QString MLCapture::_newPath(const QString &ext) const
{
    const QString dir = folder();
    QDir().mkpath(dir);
    const QString stamp = QDateTime::currentDateTime().toString(QStringLiteral("yyyyMMdd_HHmmss"));
    QString path = QDir(dir).filePath(QStringLiteral("MLGCS_%1.%2").arg(stamp, ext));
    for (int i = 2; QFileInfo::exists(path); i++) {
        path = QDir(dir).filePath(QStringLiteral("MLGCS_%1_%2.%3").arg(stamp).arg(i).arg(ext));
    }
    return path;
}

void MLCapture::_setError(const QString &e)
{
    if (_error == e) {
        return;
    }
    _error = e;
    emit errorChanged();
}

QString MLCapture::screenshot(QObject *window)
{
    QQuickWindow *w = qobject_cast<QQuickWindow *>(window);
    if (!w) {
        _setError(tr("캡처할 창을 찾지 못했습니다"));
        return QString();
    }
    const QImage img = w->grabWindow();
    if (img.isNull()) {
        _setError(tr("화면을 읽지 못했습니다"));
        return QString();
    }
    const QString path = _newPath(QStringLiteral("png"));
    if (!img.save(path, "PNG")) {
        _setError(tr("파일을 저장하지 못했습니다: %1").arg(path));
        return QString();
    }
    if (QClipboard *cb = QGuiApplication::clipboard()) {
        cb->setImage(img);
    }
    _setError(QString());
    _lastFile = path;
    emit lastFileChanged();
    emit saved(path, false);
    return path;
}

bool MLCapture::startRecording(QObject *window)
{
    if (_recording) {
        return true;
    }
    QQuickWindow *w = qobject_cast<QQuickWindow *>(window);
    if (!w) {
        _setError(tr("녹화할 창을 찾지 못했습니다"));
        return false;
    }
    _window = w;

    // frame size: the window in device pixels, at most kMaxVideoWidth wide, even width and height (H.264)
    const qreal dpr = w->effectiveDevicePixelRatio();
    int fw = int(w->width() * dpr);
    int fh = int(w->height() * dpr);
    if (fw > kMaxVideoWidth) {
        fh = int(qint64(fh) * kMaxVideoWidth / fw);
        fw = kMaxVideoWidth;
    }
    _w = fw & ~1;
    _h = fh & ~1;
    if (_w < 16 || _h < 16) {
        _setError(tr("창이 너무 작아 녹화할 수 없습니다"));
        return false;
    }

    _session  = new QMediaCaptureSession(this);
    _recorder = new QMediaRecorder(this);
    _input    = new QVideoFrameInput(this);
    _session->setVideoFrameInput(_input);
    _session->setRecorder(_recorder);

    // H.264 where this PC has an encoder for it (Windows: Media Foundation / GPU), otherwise MPEG-4 Part 2,
    // which the bundled FFmpeg always encodes; both play in the usual players
    QMediaFormat format(QMediaFormat::MPEG4);
    const QList<QMediaFormat::VideoCodec> codecs = format.supportedVideoCodecs(QMediaFormat::Encode);
    _codec = QStringLiteral("default");
    if (!_mpeg4Only && codecs.contains(QMediaFormat::VideoCodec::H264)) {
        format.setVideoCodec(QMediaFormat::VideoCodec::H264);
        _codec = QStringLiteral("H.264");
    } else if (codecs.contains(QMediaFormat::VideoCodec::MPEG4)) {
        format.setVideoCodec(QMediaFormat::VideoCodec::MPEG4);
        _codec = QStringLiteral("MPEG-4");
    }
    _recorder->setMediaFormat(format);
    // screen content (thin lines, small text) needs a higher bitrate than camera video: ~0.35 bit per pixel
    _recorder->setQuality(QMediaRecorder::HighQuality);
    _recorder->setEncodingMode(QMediaRecorder::AverageBitRateEncoding);
    _recorder->setVideoBitRate(int(qMin<qint64>(qint64(_w) * _h * _fps * 35 / 100, 12000000)));
    _recorder->setVideoFrameRate(_fps);
    _recorder->setVideoResolution(QSize(_w, _h));
    _pending = _newPath(QStringLiteral("mp4"));
    _recorder->setOutputLocation(QUrl::fromLocalFile(_pending));

    connect(_input, &QVideoFrameInput::readyToSendVideoFrame, this, [this]() { _ready = true; });
    connect(_recorder, &QMediaRecorder::errorOccurred, this, [this](QMediaRecorder::Error, const QString &msg) {
        qWarning().noquote() << "MLCAPTURE rec error" << _codec << msg << "after" << _clock.elapsed() << "ms";
        if (!_mpeg4Only && _codec == QLatin1String("H.264") && _clock.elapsed() < 10000) {
            _mpeg4Only = true;    // this PC's H.264 encoder does not work: go on with MPEG-4 from now on
            _retry = true;
        } else {
            _setError(tr("녹화 오류 (%1): %2").arg(_codec, msg));
        }
        stopRecording();
    });
    connect(_recorder, &QMediaRecorder::recorderStateChanged, this, [this](QMediaRecorder::RecorderState st) {
        if (st == QMediaRecorder::StoppedState) {
            if (_recording) {     // stopped by itself, not by the operator
                qWarning().noquote() << "MLCAPTURE rec stopped by itself" << _codec << "after" << _clock.elapsed() << "ms";
                if (!_mpeg4Only && _codec == QLatin1String("H.264") && _clock.elapsed() < 10000) {
                    _mpeg4Only = true;
                    _retry = true;
                } else if (_error.isEmpty()) {
                    _setError(tr("녹화가 저절로 멈췄습니다 (%1) — 저장 공간과 화면 녹화 권한을 확인하세요").arg(_codec));
                }
            }
            _finish();
        }
    });
    qWarning().noquote() << "MLCAPTURE rec start" << _codec << _w << "x" << _h << "@" << _fps;

    _ready = true;
    _recorder->record();
    _clock.start();
    _recording = true;
    _setError(QString());
    _frameTimer.start(1000 / _fps);
    _secTimer.start();
    emit recordingChanged();
    emit elapsedChanged();
    _grabFrame();
    return true;
}

void MLCapture::_grabFrame()
{
    if (!_recording || !_input || !_window) {
        if (_recording && !_window) {
            stopRecording();   // the window went away
        }
        return;
    }
    if (!_ready) {
        return;                // the encoder is behind: drop this frame rather than queue them up
    }
    QImage img = _window->grabWindow();
    if (img.isNull()) {
        return;
    }
    if (img.width() != _w || img.height() != _h) {
        img = img.scaled(_w, _h, Qt::IgnoreAspectRatio, Qt::SmoothTransformation);
    }
    QVideoFrame frame(img.convertToFormat(QImage::Format_RGBX8888));
    const qint64 us = _clock.nsecsElapsed() / 1000;
    frame.setStartTime(us);
    frame.setEndTime(us + 1000000 / _fps);
    if (!_input->sendVideoFrame(frame)) {
        _ready = false;
    }
}

void MLCapture::stopRecording()
{
    if (!_recording) {
        return;
    }
    _recording = false;
    _frameTimer.stop();
    _secTimer.stop();
    emit recordingChanged();
    emit elapsedChanged();
    if (_recorder && _recorder->recorderState() != QMediaRecorder::StoppedState) {
        _recorder->stop();     // the file is finished asynchronously → recorderStateChanged → _finish()
    } else {
        _finish();
    }
}

void MLCapture::_finish()
{
    if (_recording) {
        // the recorder stopped by itself (error, disk full): end the recording here as well
        _recording = false;
        _frameTimer.stop();
        _secTimer.stop();
        emit recordingChanged();
        emit elapsedChanged();
    }
    if (_retry) {               // start again with MPEG-4; the failed file is dropped
        _retry = false;
        if (!_pending.isEmpty()) {
            QFile::remove(_pending);
            _pending.clear();
        }
        qWarning().noquote() << "MLCAPTURE rec retry with MPEG-4";
        QTimer::singleShot(300, this, [this]() {
            if (_window && !_recording) {
                startRecording(_window);
            }
        });
    }
    if (!_pending.isEmpty()) {
        const QString path = _pending;
        _pending.clear();
        if (QFileInfo(path).size() > 4096) {      // a header only (no frame encoded) is not a recording
            _lastFile = path;
            emit lastFileChanged();
            emit saved(path, true);
        } else if (_error.isEmpty()) {
            _setError(tr("녹화 파일이 만들어지지 않았습니다"));
        }
    }
    if (_session) {
        _session->deleteLater();
        _session = nullptr;
    }
    if (_recorder) {
        _recorder->deleteLater();
        _recorder = nullptr;
    }
    if (_input) {
        _input->deleteLater();
        _input = nullptr;
    }
}

bool MLCapture::openFolder() const
{
    QDir().mkpath(folder());
    return QDesktopServices::openUrl(QUrl::fromLocalFile(folder()));
}

bool MLCapture::openFile(const QString &path) const
{
    return !path.isEmpty() && QDesktopServices::openUrl(QUrl::fromLocalFile(path));
}
