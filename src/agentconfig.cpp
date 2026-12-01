#include "agentconfig.h"

#include <QJsonDocument>
#include <QJsonObject>

AgentConfig::AgentConfig(const QByteArray &json)
    : m_station(QJsonDocument::fromJson(json).object().value(QLatin1String("station")).toString()),
      m_server(QJsonDocument::fromJson(json).object().value(QLatin1String("server_url")).toString()),
      m_target(QJsonDocument::fromJson(json).object().value(QLatin1String("target")).toString())
{
}

QString AgentConfig::station() const
{
    return m_station;
}

QString AgentConfig::target() const
{
    return m_target;
}

QUrl AgentConfig::stations() const
{
    QString base = m_server.trimmed();
    while (base.endsWith(QLatin1Char('/')))
        base.chop(1);
    return base.isEmpty() ? QUrl() : QUrl(base + QLatin1String("/stations"));
}
