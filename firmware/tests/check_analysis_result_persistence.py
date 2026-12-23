"""Execute the production optional-result save helper with NVS faults."""

import os
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
source = (root / "LaunchLabMini/LaunchLabMini.ino").read_text()


def braced(name):
    start = source.index(name)
    end = source.index("{", start) + 1
    depth = 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end] + "\n"


prefix = r"""
#include "decay_record.h"
#include "nvs_budget.h"
#include "nvs_record.h"
#include <cassert>
#include <cstring>
#include <iostream>
struct {bool pending=true;Decay::Record::Image bytes{};bool recordPending(){return pending;}
 const Decay::Record::Image &record(){return bytes;}void recordHandled(){pending=false;}}analysisResults;
struct {bool exists=false,fail=false,corrupt=false;unsigned writes=0;Decay::Record::Image stored{};
 unsigned lost=0;bool isKey(const char*){if(lost){--lost;return false;}return exists;}
 size_t putBytes(const char*,const void *p,size_t n){++writes;if(fail)return 0;std::memcpy(stored.data(),p,n);exists=true;return n;}
 size_t getBytes(const char*,void *p,size_t n){std::memcpy(p,stored.data(),n);if(corrupt)static_cast<uint8_t*>(p)[0]^=1;return n;}
}prefs;
struct PracticeHistory{static constexpr unsigned IMAGE_BYTES=2600;};
static unsigned available=0,unanswered=0;static bool nvsAvailable(unsigned &n){if(unanswered){--unanswered;return false;}n=available;return true;}
static bool archived=false;static bool analysisFitArchived(){return archived;}
struct {bool ok=false;void printf(const char*,bool saved,unsigned,unsigned,unsigned){ok=saved;}}Serial;
"""
tests = r"""
int main(){
 Decay::Results results;Decay::Record::encode(results,2,analysisResults.bytes);
 assert(saveAnalysisResult() && !analysisResults.pending && !prefs.writes && !Serial.ok);
 available=1000;analysisResults.pending=true;assert(saveAnalysisResult() && prefs.writes==1 && Serial.ok && !analysisResults.pending);
 prefs.fail=true;analysisResults.pending=true;assert(saveAnalysisResult() && !Serial.ok && !analysisResults.pending);
 prefs.fail=false;prefs.corrupt=true;analysisResults.pending=true;assert(saveAnalysisResult() && !Serial.ok && !analysisResults.pending);
 unsigned writes=prefs.writes;assert(saveAnalysisResult() && prefs.writes==writes);
 // NVS did not say how much room it has: asked again, and with no answer the
 // fit stays for the next settings save rather than being dropped as in a full NVS.
 prefs.corrupt=false;analysisResults.pending=true;unanswered=1;writes=prefs.writes;
 assert(saveAnalysisResult() && Serial.ok && prefs.writes==writes+1 && !analysisResults.pending);
 analysisResults.pending=true;unanswered=NvsRecord::TRIES;assert(!saveAnalysisResult() && analysisResults.pending && prefs.writes==writes+1);
 assert(saveAnalysisResult() && Serial.ok && !analysisResults.pending && prefs.writes==writes+2);
 // Room to write the record over but not to add one: a lookup NVS failed is not a new record.
 available=NvsBudget::blobEntries(PracticeHistory::IMAGE_BYTES)+NvsBudget::blobEntries(Decay::Record::BYTES);prefs.lost=1;
 analysisResults.pending=true;assert(saveAnalysisResult() && Serial.ok && !analysisResults.pending && prefs.writes==writes+3);
 available=1000;writes=prefs.writes;
 // The archive has the fit: nothing for NVS to keep, whatever room it has.
 prefs.corrupt=false;archived=true;analysisResults.pending=true;
 assert(saveAnalysisResult() && prefs.writes==writes && !analysisResults.pending);
 std::cout<<"PASS: production result save, no NVS copy of an archived fit, history reserve, read-back verification and optional failure handling\n";
}
"""
with tempfile.TemporaryDirectory(prefix="analysis-save-") as directory:
    cpp = Path(directory) / "test.cpp"
    exe = Path(directory) / "test"
    cpp.write_text(prefix + braced("static NvsBudget::Room optionalRoom(")
                   + braced("static bool saveAnalysisResult()") + tests)
    subprocess.run(
        [
            os.environ.get("CXX", "c++"),
            "-std=c++17",
            "-I" + str(root / "tests/fakes"),
            "-I" + str(root / "LaunchLabMini"),
            str(cpp),
            "-o",
            str(exe),
        ],
        check=True,
    )
    subprocess.run([str(exe)], check=True)
