#ifndef RADIOADDRESS_H
#define RADIOADDRESS_H

#include <QString>

/** Validates an optional USRP IPv4 address or host name. */
class RadioAddress
{
public:
    bool isValid(const QString &address) const;
};

#endif
