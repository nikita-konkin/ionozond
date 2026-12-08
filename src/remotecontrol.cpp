#include "remotecontrol.h"

RemoteControl::RemoteControl(bool service, bool agent, const QString &target, qint64 age, const QString &unit)
    : m_service(service), m_agent(agent), m_target(target), m_age(age), m_unit(unit)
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
    if (m_target != m_unit && m_target + QLatin1String(".service") != m_unit)
        return QString::fromUtf8("агент управляет ") + m_target;
    if (m_age < 0 || m_age >= 600)
        return QString::fromUtf8("сайт не получает отчёты");
    return QString();
}
