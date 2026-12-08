#!/bin/bash
# Build and run the reconstruction's tests inside the dev container.
#
#   docker run --rm -v N:\ds_shirp_revers_eng:/work -v F:\MyData\ND\lfs:/data:ro \
#       dschirp-dev bash /work/ionozond/tests/run_tests.sh
set -u
SRC=/work/ionozond
BUILD=/tmp/build
CAP=${CAP:-/data/cyprus1_20191023_071510.lfs}
N=${N:-16384}
NSPEC=${NSPEC:-8}
mkdir -p "$BUILD"
rc=0

QT_DIR=/usr/include/x86_64-linux-gnu/qt5
QT_INC="-I$QT_DIR -I$QT_DIR/QtCore -I$QT_DIR/QtGui -I$QT_DIR/QtWidgets -I/usr/include/qwt"
QT_LIB="-lQt5Core -lQt5Gui -lQt5Widgets -lqwt-qt5"
CXXFLAGS="-std=c++11 -Wall -Wextra -O2 -fPIC"

# The tests below compile their own source lists, so a .pro that is missing
# a source still passes them; only building every .pro shows it.
echo "=== build (every .pro target compiles and links) ==="
bash "$SRC/build.sh" || rc=1

echo
echo "=== test_igmath (differential vs original binary) ==="
g++ $CXXFLAGS -o "$BUILD/test_igmath" \
    "$SRC/tests/test_igmath.cpp" "$SRC/src/igmath.cpp" -lfftw3 -lm || exit 1
"$BUILD/test_igmath" || rc=1

echo
echo "=== test_lfs_header ==="
g++ $CXXFLAGS -o "$BUILD/test_lfs_header" \
    "$SRC/tests/test_lfs_header.cpp" "$SRC/src/lfs_header.cpp" || exit 1
"$BUILD/test_lfs_header" /data/*.lfs || rc=1

echo
echo "=== test_spectrum (C++) ==="
g++ $CXXFLAGS -o "$BUILD/test_spectrum" \
    "$SRC/tests/test_spectrum.cpp" "$SRC/src/lfs_header.cpp" "$SRC/src/igmath.cpp" \
    -lfftw3 -lm || exit 1
"$BUILD/test_spectrum" "$CAP" "$N" "$NSPEC" "$BUILD/cpp_spec.bin" || rc=1

echo
echo "=== spectrum_oracle (NumPy) ==="
python3 "$SRC/python/spectrum_oracle.py" "$CAP" "$N" "$NSPEC" "$BUILD/cpp_spec.bin" || rc=1

echo
echo "=== test_configwriter (byte-diff vs original binary output) ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_configwriter" \
    "$SRC/tests/test_configwriter.cpp" "$SRC/src/configwriter.cpp" $QT_LIB || exit 1
"$BUILD/test_configwriter" "$SRC/tests/golden" || rc=1

echo
echo "=== test_schedule ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_schedule" \
    "$SRC/tests/test_schedule.cpp" "$SRC/src/schedule.cpp" $QT_LIB || exit 1
"$BUILD/test_schedule" || rc=1

echo
echo "=== test_axes (vs the original's displayed ranges) ==="
# common.cpp defines DigitalClock (a QObject), so it needs moc
/usr/lib/qt5/bin/moc $QT_INC "$SRC/src/common.h" -o "$BUILD/moc_common.cpp"
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_axes" \
    "$SRC/tests/test_axes.cpp" "$SRC/src/common.cpp" "$BUILD/moc_common.cpp" \
    "$SRC/src/lfs_header.cpp" \
    "$SRC/src/qigcolormap.cpp" "$SRC/src/qigcolormap_tables.cpp" \
    $QT_LIB -lm || exit 1
"$BUILD/test_axes" "$CAP" || rc=1

echo
echo "=== test_verticalscale ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_verticalscale" \
    "$SRC/tests/test_verticalscale.cpp" "$SRC/src/common.cpp" "$BUILD/moc_common.cpp" \
    "$SRC/src/qigcolormap.cpp" "$SRC/src/qigcolormap_tables.cpp" \
    $QT_LIB -lm || exit 1
"$BUILD/test_verticalscale" || rc=1

echo
echo "=== test_cleaning (ionogram cleaning stages) ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_cleaning" \
    "$SRC/tests/test_cleaning.cpp" "$SRC/src/iganalytics.cpp" "$SRC/src/igmath.cpp" \
    $QT_LIB -lfftw3 -lm || exit 1
"$BUILD/test_cleaning" || rc=1

echo
echo "=== test_lfp (sidecar round-trip) ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_lfp" \
    "$SRC/tests/test_lfp.cpp" "$SRC/src/lfpfile.cpp" $QT_LIB || exit 1
"$BUILD/test_lfp" || rc=1

echo
echo "=== test_live (a capture drawn while it is written) ==="
/usr/lib/qt5/bin/moc $QT_INC "$SRC/src/qrxionogram.h" -o "$BUILD/moc_qrxionogram.cpp"
g++ $CXXFLAGS $QT_INC -I"$SRC/src" -o "$BUILD/test_live" \
    "$SRC/tests/test_live.cpp" "$SRC/src/liveionogram.cpp" \
    "$SRC/src/qrxionogram.cpp" "$BUILD/moc_qrxionogram.cpp" \
    "$SRC/src/rasterdata.cpp" "$SRC/src/lfpfile.cpp" \
    "$SRC/src/iganalytics.cpp" "$SRC/src/igmath.cpp" \
    "$SRC/src/common.cpp" "$BUILD/moc_common.cpp" "$SRC/src/lfs_header.cpp" \
    "$SRC/src/qigcolormap.cpp" "$SRC/src/qigcolormap_tables.cpp" \
    $QT_LIB -lfftw3 -lm || exit 1
QT_QPA_PLATFORM=offscreen "$BUILD/test_live" "$CAP" "$BUILD" || rc=1

echo
echo "=== test_radioaddress ==="
g++ $CXXFLAGS $QT_INC -I"$SRC/src" -o "$BUILD/test_radioaddress" \
    "$SRC/tests/test_radioaddress.cpp" "$SRC/src/radioaddress.cpp" \
    "$SRC/src/sounderenvironment.cpp" $QT_LIB || exit 1
"$BUILD/test_radioaddress" || rc=1

echo
echo "=== test_schedulecheck (collisions and values the sounder cannot take) ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_schedulecheck" \
    "$SRC/tests/test_schedulecheck.cpp" "$SRC/src/schedulecheck.cpp" \
    "$SRC/src/common.cpp" "$BUILD/moc_common.cpp" "$SRC/src/lfs_header.cpp" \
    "$SRC/src/qigcolormap.cpp" "$SRC/src/qigcolormap_tables.cpp" \
    $QT_LIB -lm || exit 1
"$BUILD/test_schedulecheck" || rc=1

echo
echo "=== test_scheduledialog ==="
/usr/lib/qt5/bin/uic "$SRC/src/scheduledialog.ui" -o "$BUILD/ui_scheduledialog.h" || exit 1
/usr/lib/qt5/bin/moc $QT_INC "$SRC/src/scheduledialog.h" -o "$BUILD/moc_scheduledialog.cpp" || exit 1
g++ $CXXFLAGS $QT_INC -I"$BUILD" -I"$SRC/src" -o "$BUILD/test_scheduledialog" \
    "$SRC/tests/test_scheduledialog.cpp" "$SRC/src/scheduledialog.cpp" "$BUILD/moc_scheduledialog.cpp" \
    "$SRC/src/schedulecheck.cpp" "$SRC/src/common.cpp" "$BUILD/moc_common.cpp" \
    "$SRC/src/lfs_header.cpp" "$SRC/src/qigcolormap.cpp" "$SRC/src/qigcolormap_tables.cpp" \
    $QT_LIB -lm || exit 1
QT_QPA_PLATFORM=offscreen "$BUILD/test_scheduledialog" || rc=1

echo
echo "=== test_buildid ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_buildid" \
    "$SRC/tests/test_buildid.cpp" "$SRC/src/buildid.cpp" $QT_LIB || exit 1
"$BUILD/test_buildid" || rc=1

echo
echo "=== test_countdown ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_countdown" \
    "$SRC/tests/test_countdown.cpp" "$SRC/src/countdown.cpp" $QT_LIB || exit 1
"$BUILD/test_countdown" || rc=1

echo
echo "=== test_diskforecast ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_diskforecast" \
    "$SRC/tests/test_diskforecast.cpp" "$SRC/src/diskforecast.cpp" $QT_LIB || exit 1
"$BUILD/test_diskforecast" || rc=1

echo
echo "=== test_sounderreport ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_sounderreport" \
    "$SRC/tests/test_sounderreport.cpp" "$SRC/src/sounderreport.cpp" $QT_LIB || exit 1
"$BUILD/test_sounderreport" || rc=1

echo
echo "=== test_archiveday ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_archiveday" \
    "$SRC/tests/test_archiveday.cpp" "$SRC/src/archiveday.cpp" $QT_LIB || exit 1
"$BUILD/test_archiveday" || rc=1

echo
echo "=== test_nascopy ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_nascopy" \
    "$SRC/tests/test_nascopy.cpp" "$SRC/src/nascopy.cpp" $QT_LIB || exit 1
"$BUILD/test_nascopy" || rc=1

echo
echo "=== test_unitlist ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_unitlist" \
    "$SRC/tests/test_unitlist.cpp" "$SRC/src/unitlist.cpp" $QT_LIB || exit 1
"$BUILD/test_unitlist" || rc=1

echo
echo "=== test_unitstatus ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_unitstatus" \
    "$SRC/tests/test_unitstatus.cpp" "$SRC/src/unitstatus.cpp" "$SRC/src/unitlist.cpp" $QT_LIB || exit 1
"$BUILD/test_unitstatus" || rc=1

echo
echo "=== test_stationdefaults ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_stationdefaults" \
    "$SRC/tests/test_stationdefaults.cpp" "$SRC/src/stationdefaults.cpp" $QT_LIB || exit 1
"$BUILD/test_stationdefaults" || rc=1

echo
echo "=== test_shmscratch ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_shmscratch" \
    "$SRC/tests/test_shmscratch.cpp" "$SRC/src/shmscratch.cpp" $QT_LIB || exit 1
"$BUILD/test_shmscratch" || rc=1

echo
echo "=== test_cpuload ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_cpuload" \
    "$SRC/tests/test_cpuload.cpp" "$SRC/src/cpuload.cpp" $QT_LIB || exit 1
"$BUILD/test_cpuload" || rc=1

echo
echo "=== test_logtail ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_logtail" \
    "$SRC/tests/test_logtail.cpp" "$SRC/src/logtail.cpp" $QT_LIB || exit 1
"$BUILD/test_logtail" || rc=1

echo
echo "=== test_lastsounding ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_lastsounding" \
    "$SRC/tests/test_lastsounding.cpp" "$SRC/src/lastsounding.cpp" "$SRC/src/lfpfile.cpp" $QT_LIB || exit 1
"$BUILD/test_lastsounding" || rc=1

echo
echo "=== test_receiver ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_receiver" \
    "$SRC/tests/test_receiver.cpp" "$SRC/src/receiver.cpp" "$SRC/src/stationdefaults.cpp" $QT_LIB || exit 1
"$BUILD/test_receiver" || rc=1

echo
echo "=== test_sounderenvfile ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_sounderenvfile"     "$SRC/tests/test_sounderenvfile.cpp" "$SRC/src/sounderenvfile.cpp" $QT_LIB || exit 1
"$BUILD/test_sounderenvfile" || rc=1

echo
echo "=== test_sounderinstance ==="
/usr/lib/qt5/bin/rcc "$SRC/ionozond.qrc" -o "$BUILD/qrc_ionozond.cpp" || exit 1
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_sounderinstance" \
    "$SRC/tests/test_sounderinstance.cpp" "$SRC/src/sounderinstance.cpp" \
    "$SRC/src/stationdefaults.cpp" "$BUILD/qrc_ionozond.cpp" $QT_LIB || exit 1
"$BUILD/test_sounderinstance" || rc=1

echo
echo "=== test_stationunits ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_stationunits"     "$SRC/tests/test_stationunits.cpp" "$SRC/src/stationunits.cpp" $QT_LIB || exit 1
"$BUILD/test_stationunits" || rc=1

echo
echo "=== test_agentconfig ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_agentconfig"     "$SRC/tests/test_agentconfig.cpp" "$SRC/src/agentconfig.cpp" $QT_LIB || exit 1
"$BUILD/test_agentconfig" || rc=1

echo
echo "=== test_sitereport ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_sitereport"     "$SRC/tests/test_sitereport.cpp" "$SRC/src/sitereport.cpp" $QT_LIB || exit 1
"$BUILD/test_sitereport" || rc=1

echo
echo "=== test_remotecontrol ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_remotecontrol"     "$SRC/tests/test_remotecontrol.cpp" "$SRC/src/remotecontrol.cpp" $QT_LIB || exit 1
"$BUILD/test_remotecontrol" || rc=1

echo
echo "=== test_journalline ==="
g++ $CXXFLAGS $QT_INC -o "$BUILD/test_journalline" \
    "$SRC/tests/test_journalline.cpp" "$SRC/src/journalline.cpp" $QT_LIB || exit 1
"$BUILD/test_journalline" || rc=1

echo
[ $rc -eq 0 ] && echo "ALL TESTS PASSED" || echo "SOME TESTS FAILED"
exit $rc
