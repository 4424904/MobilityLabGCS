#pragma once

#include <QtCore/QElapsedTimer>
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QString>
#include <QtCore/QTimer>

class QQuickWindow;
class QMediaCaptureSession;
class QMediaRecorder;
class QVideoFrameInput;

// v1.3.34 screen capture and screen recording of the GCS window only (never the rest of the desktop).
//   screenshot(window)       PNG of the window, also put on the clipboard
//   startRecording(window)   MP4 (H.264) of the window at `fps`; stopRecording() finishes the file
// Files go to Documents/MobilityLab/Captures (portable build: data/Captures next to the program).
// Nothing is uploaded anywhere.
class MLCapture : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool    recording READ recording NOTIFY recordingChanged)
    Q_PROPERTY(int     elapsedSec READ elapsedSec NOTIFY elapsedChanged)
    Q_PROPERTY(QString lastFile  READ lastFile  NOTIFY lastFileChanged)
    Q_PROPERTY(QString error     READ error     NOTIFY errorChanged)
    Q_PROPERTY(QString folder    READ folder    CONSTANT)
    Q_PROPERTY(int     fps       READ fps       WRITE setFps NOTIFY fpsChanged)

public:
    explicit MLCapture(QObject *parent = nullptr);
    ~MLCapture() override;

    bool    recording()  const { return _recording; }
    int     elapsedSec() const { return _recording ? int(_clock.elapsed() / 1000) : 0; }
    QString lastFile()   const { return _lastFile; }
    QString error()      const { return _error; }
    QString folder()     const;
    int     fps()        const { return _fps; }
    void    setFps(int fps);

    // returns the saved file path, or "" (error says why)
    Q_INVOKABLE QString screenshot(QObject *window);
    Q_INVOKABLE bool    startRecording(QObject *window);
    Q_INVOKABLE void    stopRecording();
    Q_INVOKABLE bool    openFolder() const;
    Q_INVOKABLE bool    openFile(const QString &path) const;

signals:
    void recordingChanged();
    void elapsedChanged();
    void lastFileChanged();
    void errorChanged();
    void fpsChanged();
    void saved(const QString &path, bool video);

private:
    QString _newPath(const QString &ext) const;
    void    _setError(const QString &e);
    void    _grabFrame();
    void    _finish();

    QPointer<QQuickWindow> _window;
    QMediaCaptureSession  *_session  = nullptr;
    QMediaRecorder        *_recorder = nullptr;
    QVideoFrameInput      *_input    = nullptr;
    QTimer                 _frameTimer;
    QTimer                 _secTimer;
    QElapsedTimer          _clock;
    QString                _lastFile;
    QString                _pending;
    QString                _error;
    int                    _fps       = 10;
    int                    _w         = 0;
    int                    _h         = 0;
    bool                   _recording = false;
    bool                   _ready     = true;
    // v1.3.37: a PC whose H.264 encoder (often a laptop GPU encoder) refuses to start used to end the recording
    // at once without a word. Now the first such failure restarts it with MPEG-4 (software, always there).
    bool                   _mpeg4Only = false;
    bool                   _retry     = false;
    QString                _codec;
};
