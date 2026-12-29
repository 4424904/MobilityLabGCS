#pragma once

#include <QtCore/QHash>
#include <QtCore/QList>
#include <QtCore/QObject>
#include <QtCore/QVariantList>

class Vehicle;

/// v1.3.41 the flight controller's text messages (STATUSTEXT) per vehicle, in plain Korean where the
/// message is a known one, the original always kept. Shown in the vehicle status window of the top bar
/// (it replaced QGC's status drawer) — read only; nothing is sent to the vehicle.
class MLFcMessages : public QObject
{
    Q_OBJECT
public:
    explicit MLFcMessages(QObject *parent = nullptr);

    /// newest first: {time "HH:mm:ss", sev (MAV_SEVERITY 0-7), level "error"|"warning"|"info", text, orig}
    Q_INVOKABLE QVariantList messages(int sysid, int max = 50) const;
    Q_INVOKABLE int unread(int sysid) const;
    /// errors + warnings not yet seen
    Q_INVOKABLE int unreadProblems(int sysid) const;
    Q_INVOKABLE void markRead(int sysid);
    Q_INVOKABLE void clear(int sysid);
    /// plain Korean for a known flight-controller message (PX4 / ArduPilot), else the text as it came
    Q_INVOKABLE QString ko(const QString &text) const;

signals:
    void changed(int sysid);

private:
    struct Msg {
        qint64 ms;
        int sev;
        QString orig;
        QString ko;
    };
    void _add(Vehicle *v);
    QHash<int, QList<Msg>> _msgs;
    QHash<int, int> _read;          // messages counted as read (from the oldest)
};
