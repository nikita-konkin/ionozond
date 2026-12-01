#ifndef AGENTCONFIG_H
#define AGENTCONFIG_H

#include <QByteArray>
#include <QString>
#include <QUrl>

/** What the console needs from the site agent's JSON config: the name the
 * station reports under, the server's address and the systemd unit the
 * site's Start and Stop act on. The config also holds the agent's token; it
 * is never kept here, so nothing built from this object can show or log it. */
class AgentConfig final
{
public:
    explicit AgentConfig(const QByteArray &json);
    QString station() const;
    QString target() const;
    QUrl stations() const;

private:
    QString m_station;
    QString m_server;
    QString m_target;
};

#endif
