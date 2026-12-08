#-------------------------------------------------
# ionozond - the ionosonde viewer
#
# Original build: Qt 5.9.1 + Qwt 6 + FFTW3, GCC 5.4 / Ubuntu 16.04.
# This tree targets Qt 5.15 + Qwt 6.1 on Linux; see NOTES.md.
#-------------------------------------------------

QT       += core gui widgets network

TARGET   = ionozond
TEMPLATE = app
CONFIG  += c++11

# Qwt: Debian/Ubuntu install headers in /usr/include/qwt and name the
# library libqwt-qt5. Override on the qmake command line if yours differs.
QWT_INCLUDE = $$(QWT_INCLUDE)
isEmpty(QWT_INCLUDE): QWT_INCLUDE = /usr/include/qwt
INCLUDEPATH += $$QWT_INCLUDE

# uic writes #include "common.h" for the promoted DigitalClock widget
INCLUDEPATH += $$PWD/src

LIBS += -lqwt-qt5 -lfftw3 -lm

DEFINES += QT_DEPRECATED_WARNINGS

SOURCES += \
    src/main.cpp \
    src/common.cpp \
    src/igmath.cpp \
    src/lfs_header.cpp \
    src/configwriter.cpp \
    src/schedule.cpp \
    src/schedulecheck.cpp \
    src/stationstack.cpp \
    src/archiveday.cpp \
    src/buildid.cpp \
    src/countdown.cpp \
    src/cpuload.cpp \
    src/diskforecast.cpp \
    src/lastsounding.cpp \
    src/logtail.cpp \
    src/nascopy.cpp \
    src/shmscratch.cpp \
    src/sounderreport.cpp \
    src/stationdefaults.cpp \
    src/qigcolormap.cpp \
    src/qigcolormap_tables.cpp \
    src/rasterdata.cpp \
    src/lfpfile.cpp \
    src/qrxionogram.cpp \
    src/iganalytics.cpp \
    src/datetimescaledraw.cpp \
    src/snrvariationswidget.cpp \
    src/pdpvariationswidget.cpp \
    src/qigframe.cpp \
    src/ionogramviewer.cpp \
    src/liveionogram.cpp \
    src/cpusparkline.cpp \
    src/receiver.cpp \
    src/parametersdialog.cpp \
    src/radioaddress.cpp \
    src/sounderenvironment.cpp \
    src/scheduledialog.cpp \
    src/unitlist.cpp \
    src/unitstatus.cpp \
    src/sounderenvfile.cpp \
    src/sounderinstance.cpp \
    src/stationunits.cpp \
    src/agentconfig.cpp \
    src/sitereport.cpp \
    src/remotecontrol.cpp \
    src/journalline.cpp \
    src/frmmain.cpp

HEADERS += \
    src/common.h \
    src/igmath.h \
    src/lfs_header.h \
    src/configwriter.h \
    src/radioaddress.h \
    src/sounderenvironment.h \
    src/schedule.h \
    src/schedulecheck.h \
    src/stationstack.h \
    src/archiveday.h \
    src/buildid.h \
    src/countdown.h \
    src/cpuload.h \
    src/diskforecast.h \
    src/lastsounding.h \
    src/logtail.h \
    src/nascopy.h \
    src/shmscratch.h \
    src/sounderreport.h \
    src/stationdefaults.h \
    src/qigcolormap.h \
    src/rasterdata.h \
    src/rasterintervals.h \
    src/lfpfile.h \
    src/qrxionogram.h \
    src/iganalytics.h \
    src/datetimescaledraw.h \
    src/snrvariationswidget.h \
    src/pdpvariationswidget.h \
    src/qigframe.h \
    src/ionogramviewer.h \
    src/liveionogram.h \
    src/cpusparkline.h \
    src/receiver.h \
    src/parametersdialog.h \
    src/scheduledialog.h \
    src/unitlist.h \
    src/unitstatus.h \
    src/sounderenvfile.h \
    src/sounderinstance.h \
    src/stationunits.h \
    src/agentconfig.h \
    src/sitereport.h \
    src/remotecontrol.h \
    src/journalline.h \
    src/frmmain.h

FORMS += \
    src/frmmain.ui \
    src/parametersdialog.ui \
    src/scheduledialog.ui

RESOURCES += ionozond.qrc
