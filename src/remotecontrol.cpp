#include "remotecontrol.h"

RemoteControl::RemoteControl(bool service, bool agent, const QString &target, qint64 age)
    : m_service(service), m_agent(agent), m_target(target), m_age(age)
{
}

bool RemoteControl::on() const
{
    return reason().isEmpty();
}

QString RemoteControl::text() const
{
    return on() ? QString::fromUtf8("Удалённое управление: вкл · сайт управляет службой")
                : QString::fromUtf8("Удалённое управление: выкл · ") + reason();
}

QString RemoteControl::reason() const
{
    if (!m_service)
        return QString::fromUtf8("зонд не установлен как служба");
    if (!m_agent)
        return QString::fromUtf8("агент сайта не запущен");
    if (m_target.isEmpty())
        return QString::fromUtf8("у агента нет цели");
    if (m_target != QLatin1String("ionozond-sounder.service") && m_target != QLatin1String("ionozond-sounder"))
        return QString::fromUtf8("агент управляет ") + m_target;
    if (m_age < 0 || m_age >= 600)
        return QString::fromUtf8("сайт не получает отчёты");
    return QString();
}
