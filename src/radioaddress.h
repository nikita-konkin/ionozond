#ifndef RADIOADDRESS_H
#define RADIOADDRESS_H

#include <QString>

/** The USRP address an operator types into the parameters dialog: an IPv4
 * address or a host name, or empty to leave the station default in force. */
class RadioAddress
{
public:
    bool isValid(const QString &address) const;
};

#endif
