#include "radioaddress.h"

#include <QHostAddress>
#include <QRegExp>

bool RadioAddress::isValid(const QString &address) const
{
    if (address.isEmpty())
        return true;
    QHostAddress ip;
    if (ip.setAddress(address) && ip.protocol() == QAbstractSocket::IPv4Protocol)
        return true;
    static const QRegExp host(QLatin1String("^(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*$"));
    return host.exactMatch(address);
}
