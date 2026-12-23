"""The sketch's history log glue for host harnesses that compile its functions.

glue(source, functions) gives the NOR flash fake, the log's globals and the
named helper functions extracted from the sketch. Until a harness opens
`historyLog` (historyLog.open(spiffsFlash)), the log stays closed and the
sketch takes its NVS path, as before 0.18.
"""
import re
from pathlib import Path

TESTS = Path(__file__).resolve().parent

HELPERS = ('historyUnsaved', 'bestsUnsaved', 'logHistory', 'logBests', 'rivalsUnsaved', 'logRivals')
# The battle records' two helpers: real in every harness, the log open or closed.
RIVAL_HELPERS = ('rivalsUnsaved', 'logRivals')


def function(source, name):
    match = re.search(r'(?:LOOP_HELPER )?static \w+ ' + name + r'\(', source)
    start = match.start()
    cursor = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[cursor] == '{') - (source[cursor] == '}')
        cursor += 1
    return source[start:cursor].replace('LOOP_HELPER ', '')


def result_page(source):
    """The pages a pull's result opens on, for harnesses compiling a function
    that asks; needs `controls` and the three page flags declared before it.
    Nothing for a sketch from before it (1.0.0)."""
    return function(source, 'resultPage') + '\n' if 'static bool resultPage(' in source else ''


def boot_from(source):
    """Where the sketch's history, bests and power log came from at boot."""
    end = '} bootFrom;'
    start = source.rindex('static struct {', 0, source.index(end))
    return source[start:source.index(end, start) + len(end)] + '\n'


def glue(source, functions=HELPERS, boot_pick=False):
    head = (f'#include "{TESTS.parent / "LaunchLabMini/history_log.h"}"\n#include "{TESTS / "fakes/nor_flash.h"}"\n'
            'using SpiffsFlash=NorFlash;\n'
            'static SpiffsFlash spiffsFlash;static HistoryLog::Store<SpiffsFlash> historyLog;\n'
            'static uint32_t loggedHistory=0,loggedBests=0;\nstatic uint32_t powerMirror=0;\n'
            'static Battle::Book rivals;static uint32_t loggedRivals=0;\n'
            + boot_from(source) +
            # A copy that did not read at boot: only a harness with the boot choice has one.
            ('static bool resolveUnread();\n' if boot_pick else '[[maybe_unused]] static bool resolveUnread(){return true;}\n'))
    return head + '\n'.join(function(source, name) for name in functions) + '\n'


def closed(source):
    """For harnesses with their own simplified stores and Snapshot: the
    globals and the sketch's behaviour with the log closed (NVS pending, the
    log never written), as before 0.18."""
    return glue(source, RIVAL_HELPERS) + ('static bool historyUnsaved(){return practiceStore.pending(practice);}\n'
                               'static bool bestsUnsaved(){return bestStore.pending(personalBests);}\n'
                               'static bool logHistory(){return false;}\nstatic bool logBests(){return false;}\n'
                               'template<class S> static void tickHistoryLog(uint32_t,const S &){}\n')
