#include "MLUi.h"
#include "FactMetaData.h"

#include "AppSettings.h"
#include "AudioOutput.h"
#include "Fact.h"
#include "JsonParsing.h"
#include "SettingsManager.h"

#include <QtCore/QCoreApplication>
#include <QtCore/QFile>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QLocale>
#include <QtCore/QLoggingCategory>
#include <QtCore/QMetaProperty>
#include <QtCore/QSettings>
#include <QtQml/QQmlApplicationEngine>

Q_LOGGING_CATEGORY(MLUiLog, "MobilityLab.Ui")

bool MLJsonTranslator::loadJson(const QString &path)
{
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly)) {
        return false;
    }
    const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
    _map.clear();
    for (auto it = o.begin(); it != o.end(); ++it) {
        const QString v = it.value().toString();
        if (!v.isEmpty() && !it.key().startsWith(QLatin1Char('_'))) {
            _map.insert(it.key(), v);
        }
    }
    return !_map.isEmpty();
}

QString MLJsonTranslator::translate(const char *, const char *sourceText, const char *, int) const
{
    // MobilityLab strings are unique in Korean, so the context is not needed
    return sourceText ? _map.value(QString::fromUtf8(sourceText)) : QString();
}

MLUi::MLUi(QObject *parent)
    : QObject(parent)
{
    _lang = QSettings().value(QStringLiteral("MobilityLab/uiLanguage"), QStringLiteral("ko")).toString() == QLatin1String("en") ? QStringLiteral("en")
                                                                                                                              : QStringLiteral("ko");
}

void MLUi::attach(QQmlApplicationEngine *engine)
{
    _engine = engine;
    _apply(false);
}

void MLUi::setLanguage(const QString &lang)
{
    const QString l = lang == QLatin1String("en") ? QStringLiteral("en") : QStringLiteral("ko");
    if (l == _lang) {
        return;
    }
    _lang = l;
    QSettings().setValue(QStringLiteral("MobilityLab/uiLanguage"), l);
    // QGC's own strings follow (its language fact reloads its translators)
    // The screen is retranslated live below, so QGC's blocking "restart application" dialog is
    // not shown; the console notes that QGC's own settings-page labels follow after a restart.
    Fact *fact = SettingsManager::instance()->appSettings()->qLocaleLanguage();
    FactMetaData *meta = fact->metaData();
    const bool reboot = meta && meta->qgcRebootRequired();
    if (meta) {
        meta->setQGCRebootRequired(false);
    }
    fact->setRawValue(l == QLatin1String("en") ? QLocale::English : QLocale::Korean);
    if (meta) {
        meta->setQGCRebootRequired(reboot);
    }
    _apply(true);
    emit languageChanged();
}

// QGC builds the settings groups' Fact metadata (labels, descriptions, choices from
// <Name>.SettingsGroup.json) before its JSON translator is loaded, so those texts stay English
// in the application settings even with Korean selected. Re-apply the JSON translation to them
// (v1.3.4); the English originals are kept so switching back to English restores them.
void MLUi::_retranslateSettings()
{
    struct Orig { QString label, shortDesc, longDesc; QStringList enums; };
    static QHash<FactMetaData *, Orig> orig;
    SettingsManager *sm = SettingsManager::instance();
    if (!sm) {
        return;
    }
    const bool english = _lang == QLatin1String("en");
    QTranslator *tr = JsonParsing::translator();
    int changed = 0;
    const QMetaObject *smo = sm->metaObject();
    for (int i = smo->propertyOffset(); i < smo->propertyCount(); i++) {
        QObject *group = smo->property(i).read(sm).value<QObject *>();
        if (!group) {
            continue;
        }
        QString name = QString::fromLatin1(group->metaObject()->className());
        if (name.endsWith(QLatin1String("Settings"))) {
            name.chop(8);
        }
        const QByteArray ctx = (name + QStringLiteral(".SettingsGroup.json")).toUtf8();
        const QByteArray cls(group->metaObject()->className());
        // JSON metadata first; texts some groups set in C++ (e.g. UnitsSettings::tr) come from the
        // source translation in the class's own context
        auto xl = [&](const QString &s) {
            if (english || s.isEmpty()) {
                return s;
            }
            const QByteArray src = s.toUtf8();
            QString t = tr ? tr->translate(ctx.constData(), src.constData()) : QString();
            if (t.isEmpty()) {
                t = QCoreApplication::translate(cls.constData(), src.constData());
            }
            return t.isEmpty() ? s : t;
        };
        const QMetaObject *gmo = group->metaObject();
        for (int k = gmo->propertyOffset(); k < gmo->propertyCount(); k++) {
            Fact *fact = qobject_cast<Fact *>(gmo->property(k).read(group).value<QObject *>());
            FactMetaData *md = fact ? fact->metaData() : nullptr;
            if (!md) {
                continue;
            }
            if (!orig.contains(md)) {
                orig.insert(md, {md->label(), md->shortDescription(), md->longDescription(), md->enumStrings()});
            }
            const Orig &o = orig.value(md);
            md->setLabel(xl(o.label));
            md->setShortDescription(xl(o.shortDesc));
            md->setLongDescription(xl(o.longDesc));
            if (!o.enums.isEmpty() && o.enums.size() == md->enumValues().size()) {
                const QString joined = o.enums.join(QLatin1Char(','));
                const QString joinedTr = xl(joined);
                QStringList e = joinedTr.split(QLatin1Char(','));
                if (joinedTr == joined || e.size() != o.enums.size()) {   // not one JSON entry: item by item
                    e.clear();
                    for (const QString &item : o.enums) {
                        e << xl(item);
                    }
                }
                md->setEnumInfo(e, md->enumValues());
            }
            changed++;
        }
    }
    qCInfo(MLUiLog) << "settings texts retranslated:" << changed << (english ? "en" : "ko");
}

void MLUi::_apply(bool retranslate)
{
    if (_installed) {
        QCoreApplication::removeTranslator(&_tr);
        _installed = false;
    }
    if (_lang == QLatin1String("en") && (_tr.isEmpty() ? _tr.loadJson(QStringLiteral(":/MobilityLab/i18n/en.json")) : true)) {
        QCoreApplication::installTranslator(&_tr);
        _installed = true;
    }
    _retranslateSettings();
    if (retranslate && _engine) {
        _engine->retranslate();
    }
}

void MLUi::say(const QString &text)
{
    if (!text.trimmed().isEmpty()) {
        AudioOutput::instance()->say(text);
    }
}
