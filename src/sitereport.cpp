#include "sitereport.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

namespace {

QJsonObject entry(const QJsonDocument &document, const QString &station)
{
    const QJsonArray stations = document.object().value(QLatin1String("stations")).toArray();
    for (const QJsonValue &value : stations)
        if (value.toObject().value(QLatin1String("station")).toString() == station)
            return value.toObject();
    return QJsonObject();
}

qint64 ageOf(const QJsonObject &object, const QDateTime &now)
{
    const QDateTime last = QDateTime::fromString(
        object.value(QLatin1String("last_report")).toString(), Qt::ISODate);
    return last.isValid() ? qMax(Q_INT64_C(0), last.secsTo(now)) : -1;
}

}

SiteReport::SiteReport(const QByteArray &json, const QString &station, const QDateTime &now)
    : m_parsed(QJsonDocument::fromJson(json).isObject()),
      m_listed(!entry(QJsonDocument::fromJson(json), station).isEmpty()),
      m_healthy(entry(QJsonDocument::fromJson(json), station).value(QLatin1String("healthy")).toBool()),
      m_age(ageOf(entry(QJsonDocument::fromJson(json), station), now))
{
}

qint64 SiteReport::age() const
{
    return m_age;
}

QString SiteReport::text() const
{
    if (!m_parsed)
        return QString::fromUtf8("ответ сайта не разобран");
    if (!m_listed)
        return QString::fromUtf8("станции нет на сайте");
    if (m_age < 0)
        return QString::fromUtf8("отчётов не было");
    return QString::fromUtf8("отчёт %1 назад · %2")
        .arg(m_age < 3600 ? QString::fromUtf8("%1 мин").arg(m_age / 60)
             : m_age < 172800 ? QString::fromUtf8("%1 ч").arg(m_age / 3600)
                              : QString::fromUtf8("%1 дн.").arg(m_age / 86400))
        .arg(m_healthy ? QString::fromUtf8("✓") : QString::fromUtf8("✗"));
}

int SiteReport::level() const
{
    return m_age < 0 || m_age >= 600 ? 2 : m_healthy ? 0 : 1;
}
