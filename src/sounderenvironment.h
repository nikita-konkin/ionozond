#ifndef SOUNDERENVIRONMENT_H
#define SOUNDERENVIRONMENT_H

#include <QProcessEnvironment>
#include <QString>

/** The sounder's environment with RADIO_ADDR set when the operator gave an
 * address, so it overrides /etc/default/ionozond; untouched otherwise. */
QProcessEnvironment sounderEnvironmentWithRadioAddress(
    QProcessEnvironment environment, const QString &radioAddress);

#endif
