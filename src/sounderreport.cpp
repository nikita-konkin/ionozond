#include "sounderreport.h"

SounderReport::SounderReport()
    : m_lock(-1)
{
}

void SounderReport::take(const QString &line, const QDateTime &now)
{
    if (line.contains(QLatin1String("GPS locked")))
        m_lock = 1;
    if (line.contains(QLatin1String("GPS LOST LOCK")) || line.contains(QLatin1String("GPSDO not locked")))
        m_lock = 0;
    const QStringList fields = line.trimmed().split(QLatin1Char(' '), Qt::SkipEmptyParts);
    if (fields.size() < 3 || fields.at(0) != QLatin1String("STATUS"))
        return;
    const QString state = fields.at(2);
    const QString key = fields.at(1) + QLatin1Char(' ');
    m_fields.insert(key + QLatin1String("now"), fields);
    if (state == QLatin1String("waiting") && fields.size() >= 5)
        m_fields.insert(key + QLatin1String("window"), fields);
    if (QStringList({QLatin1String("clean"), QLatin1String("degraded"), QLatin1String("failed")}).contains(state))
        m_fields.insert(key + QLatin1String("verdict"), fields);
    if (state == QLatin1String("failed"))
        m_failures.append(now.toUTC().date());
}

QDateTime SounderReport::start(const QString &station) const
{
    const QStringList fields = m_fields.value(station + QLatin1String(" window"));
    return fields.isEmpty() ? QDateTime() : QDateTime::fromMSecsSinceEpoch(fields.at(3).toLongLong() * 1000, Qt::UTC);
}

QDateTime SounderReport::stop(const QString &station) const
{
    const QStringList fields = m_fields.value(station + QLatin1String(" window"));
    return fields.isEmpty() ? QDateTime() : QDateTime::fromMSecsSinceEpoch(fields.at(4).toLongLong() * 1000, Qt::UTC);
}

double SounderReport::progress(const QString &station) const
{
    const QStringList fields = m_fields.value(station + QLatin1String(" now"));
    return fields.size() >= 4 && fields.at(2) == QLatin1String("capturing") ? fields.at(3).toDouble() : -1.0;
}

QString SounderReport::verdict(const QString &station) const
{
    return m_fields.value(station + QLatin1String(" verdict")).value(2);
}

int SounderReport::failures(const QDate &day) const
{
    return m_failures.count(day);
}

int SounderReport::lock() const
{
    return m_lock;
}
