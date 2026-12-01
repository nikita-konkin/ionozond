#include "radioaddress.h"

#include <QRegularExpression>

bool RadioAddress::isValid(const QString &address) const
{
    static const QRegularExpression ipv4(QLatin1String(
        R"(^((25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$)"));
    static const QRegularExpression host(QLatin1String(
        R"(^(?=.*[A-Za-z])(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*$)"));
    return address.isEmpty() || ipv4.match(address).hasMatch() || host.match(address).hasMatch();
}
