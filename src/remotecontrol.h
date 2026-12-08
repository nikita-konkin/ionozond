#ifndef REMOTECONTROL_H
#define REMOTECONTROL_H

#include <QString>

/** Whether the site can start and stop this station's sounder, and if not,
 * the first reason why. It can when the sounder is installed as
 * the selected systemd unit, the site's agent is running, the agent's target
 * is that unit, and the site has had a report from the station within the
 * last ten minutes (`age` in seconds, negative when unknown). */
class RemoteControl final
{
public:
    RemoteControl(bool service, bool agent, const QString &target, qint64 age, const QString &unit);
    bool on() const;
    QString text() const;

private:
    QString reason() const;
    bool m_service;
    bool m_agent;
    QString m_target;
    qint64 m_age;
    QString m_unit;
};

#endif
