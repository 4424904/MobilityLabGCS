#pragma once

#include <QtCore/QHash>
#include <QtCore/QObject>
#include <QtCore/QPointer>
#include <QtCore/QStringList>
#include <QtCore/QVariantList>
#include <QtCore/QVariantMap>

class Vehicle;
class MissionItem;

// v1.3.19 예시 미션 — ready-made missions for 1, 2, 3 or 4 vehicles (patrol square, circle, survey grid,
// concentric circles, area split …). The operator picks one, adjusts size / altitude / speed / direction,
// sees the paths (preview + checks), then sends them: one mission per vehicle, each read back and compared.
//
// Safety by construction, nothing automatic:
//  - every vehicle flies on its own altitude layer (base + step × layer, lowest vehicle ID lowest) from takeoff to
//    landing; it takes off over its own launch point, climbs, flies the pattern, comes back over its launch
//    point at that layer and lands there (no RTL: no climb to an RTL altitude)
//  - checks before sending: each vehicle's position known, on the ground and disarmed, paths of different
//    vehicles that come close horizontally are reported with their altitude separation, the altitude limit of
//    the test site (25 m) and the distance from the centre are shown as warnings
//  - sending writes the mission only (no geofence, no parameters); starting is the operator's two-press command
//  - nothing is sent while ACACT runs (it owns those missions)
class MLMissionTemplates : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString busy READ busy NOTIFY changed)
    Q_PROPERTY(QVariantList sent READ sent NOTIFY changed)      // [{sysid, template, items, ok, message}]
    Q_PROPERTY(QString lastTemplate READ lastTemplate NOTIFY changed)

public:
    explicit MLMissionTemplates(QObject *parent = nullptr);

    /// templates for n vehicles (n = 1..4): [{id, n, title, desc, minutes}]
    Q_INVOKABLE QVariantList templates(int n) const;
    /// paths and checks for a template:
    ///   params {scale, baseAlt, altStep, speed, heading, centerLat, centerLon (0 = centre of the vehicles)}
    ///   sysids  the vehicles to use (as many as the template needs)
    /// → {ok, errors[], warnings[], vehicles:[{sysid, layer, alt, path:[{x,y}], home:{x,y}, lengthM, seconds, items}],
    ///    seconds (longest), extent (m), center:{lat,lon}}
    Q_INVOKABLE QVariantMap preview(const QString &id, const QVariantMap &params, const QVariantList &sysids) const;
    /// write the missions (after preview ok); progress in busy / sent; voice "upload_ok/fail" per vehicle from MissionManager
    Q_INVOKABLE bool send(const QString &id, const QVariantMap &params, const QVariantList &sysids);
    Q_INVOKABLE void clearSent();
    // v1.3.23 미션 계획 창: put a 1-vehicle template into the plan editor (appended after what is there) as
    // takeoff → waypoints (altitude, hold, speed) → waypoint above home → land; the operator edits and uploads as usual
    Q_INVOKABLE QVariantMap loadToPlan(QObject *missionController, const QString &id, const QVariantMap &params, double homeLat, double homeLon);
    // v1.3.37 미션 계획 창 [전체 이동]: the drawn route moves as one piece. Takeoff, land, return and points
    // sitting at the planned home stay where they are (the vehicle takes off and lands there); pattern items
    // (survey etc.) are not moved. planMovable → {count, skipped, lat, lon (centre of the moving points)}
    Q_INVOKABLE QVariantMap planMovable(QObject *missionController) const;
    /// move those points by distance (m) towards azimuth (deg) → number moved
    Q_INVOKABLE int planTranslate(QObject *missionController, double distance, double azimuth);
    /// v1.3.38 turn those points about (lat, lon) by deg (clockwise, as a compass) → number turned
    Q_INVOKABLE int planRotate(QObject *missionController, double lat, double lon, double deg);
    /// true when sysid holds the template mission this panel sent (same item count on the vehicle)
    Q_INVOKABLE bool holdsSent(int sysid) const;
    /// formation sent last: where each vehicle is — {active, ready, vehicles:[{sysid, state: ground|moving|waiting|gone, dist}]}
    /// (each vehicle waits at its formation start point; ready = all there)
    Q_INVOKABLE QVariantMap formationState() const;
    /// [편대 출발]: release every vehicle of the formation at the same moment (only when all wait at their start point)
    Q_INVOKABLE bool formationGo();

    QString busy() const { return _busy; }
    QVariantList sent() const { return _sent; }
    QString lastTemplate() const { return _lastTemplate; }

signals:
    void changed();
    void allSent(bool ok);

private:
    // speed: ground speed for the leg into this waypoint (0 = keep); formation templates set it per vehicle and leg
    struct Wp { double x = 0, y = 0, dz = 0, hold = 0; double speed = 0; bool homeRel = false; };
    using Path = QList<Wp>;
    // kind: "basic" | "show" (화려한) | "formation" (편대); timed: keyframes shared by all vehicles, each leg flown in the
    // same time by every vehicle (per-vehicle speeds), so the formation keeps its shape
    struct Tpl { QString id; int n; QString title, desc; QString kind = QStringLiteral("basic"); bool timed = false; };
    struct Plan {
        bool ok = false;
        QStringList errors, warnings;
        double lat0 = 0, lon0 = 0;
        struct V { int sysid = 0; int layer = 0; double alt = 0; double hx = 0, hy = 0; double hlat = 0, hlon = 0;
                   Path path; double length = 0, seconds = 0; };
        QList<V> v;
        double seconds = 0, extent = 0;
        bool timed = false;
        double formationSeconds = 0;
        QStringList notes;
    };

    QList<Tpl> _all() const;
    QList<Path> _slots(const QString &id, double s) const;
    QList<Path> _frames(const QString &id, double s) const;     // keyframes per slot of a timed (formation) template
    Plan _plan(const QString &id, const QVariantMap &params, const QVariantList &sysids) const;
    void _sendNext(QList<int> queue, bool ok);
    Vehicle *_vehicle(int sysid) const;
    void _toLatLon(const Plan &p, double x, double y, double heading, double *lat, double *lon) const;

    QString _busy;
    QVariantList _sent;
    QString _lastTemplate;
    Plan _sending;
    double _sendHeading = 0;
    double _sendSpeed = 3.0;
    QHash<int, int> _sentCount;          // sysid → mission item count sent (verified)
    // formation: the start waypoint (where each vehicle waits) and the item after it, per sysid
    struct Start { int seq = 0; double lat = 0, lon = 0, alt = 0; };
    QHash<int, Start> _start;
    QList<int> _formationIds;
};
