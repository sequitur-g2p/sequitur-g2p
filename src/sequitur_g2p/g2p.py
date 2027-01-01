#!/usr/bin/env python

"""
Grapheme-to-Phoneme Conversion

Samples can be either in plain format (one word per line followed by
phonetic transcription) or Bliss XML Lexicon format.
"""

__author__ = "Maximilian Bisani"
__version__ = "$LastChangedRevision: 1667 $"
__date__ = "$LastChangedDate: 2007-06-02 16:32:35 +0200 (Sat, 02 Jun 2007) $"
__copyright__ = "Copyright (c) 2004-2005  RWTH Aachen University"
__license__ = """
This program is free software; you can redistribute it and/or modify
it under the terms of the GNU General Public License Version 2 (June
1991) as published by the Free Software Foundation.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program; if not, you will find it at
http://www.gnu.org/licenses/gpl.html, or write to the Free Software
Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110,
USA.

Should a provision of no. 9 and 10 of the GNU General Public License
be invalid or become invalid, a valid provision is deemed to have been
agreed upon which comes closest to what the parties intended
commercially. In any case guarantee/warranty shall be limited to gross
negligent actions or intended actions or fraudulent concealment.
"""

import codecs
import functools
import io
import math
import sys
from xml.etree.ElementTree import ElementTree

from . import SequiturTool
from .misc import checkInputs, gOpenIn, gOpenInBinary, gOpenOut, openOut
from .sequitur import Translator


# ===========================================================================
def loadPlainSample(fname, encoding=None):
    return parsePlainSample(gOpenIn(fname, encoding))


def parsePlainSample(lines):
    sample = []
    for line in lines:
        fields = line.split()
        if not fields:
            continue
        left = tuple(fields[0])
        right = tuple(fields[1:])
        sample.append((left, right))
    return sample


def pronunciationsFromXmlLexicon(xml):
    pronunciations = {}
    lexicon = xml.getroot()
    for lemma in lexicon.iter("lemma"):
        orth = [orth.text.strip() for orth in lemma.findall("orth") if orth.text is not None]
        phon = [tuple((phon.text or "").split()) for phon in lemma.findall("phon")]
        # a spelling can be listed twice; every spelling needs a list of its own
        for w in dict.fromkeys(orth):
            pronunciations.setdefault(w, []).extend(phon)
    return pronunciations


def loadXml(fname):
    "The encoding is specified in the file itself."
    with gOpenInBinary(fname) as f:
        return ElementTree(file=f)


def loadBlissLexicon(fname):
    return entriesFromXmlLexicon(loadXml(fname))


def entriesFromXmlLexicon(xml, sort=True):
    pronunciations = pronunciationsFromXmlLexicon(xml)
    result = [
        (orth, phon)
        for orth in pronunciations
        if not (orth.startswith("[") and orth.endswith("]"))
        for phon in pronunciations[orth]
    ]
    if sort:
        result.sort()
    return result


def loadG2PSample(fname, encoding=None, sortXml=True):
    if fname == "-":
        sample = loadPlainSample(fname, encoding)
    else:
        # open the file only once, because it could be a pipe
        with gOpenInBinary(fname) as f:
            data = f.read()
        start = data[:20]
        if start.startswith(codecs.BOM_UTF8):
            start = start[len(codecs.BOM_UTF8) :]
        if start.startswith((b"<?xml", b"<lexicon")):
            xml = ElementTree(file=io.BytesIO(data))
            sample = [(tuple(orth), tuple(phon)) for orth, phon in entriesFromXmlLexicon(xml, sortXml)]
        else:
            sample = parsePlainSample(io.TextIOWrapper(io.BytesIO(data), encoding=encoding))
    return sample


def loadPronunciations(fname, encoding=None):
    "All pronunciations of each word, in the order of the file."
    pronunciations = {}
    for orth, phon in loadG2PSample(fname, encoding, sortXml=False):
        pronunciations.setdefault(orth, []).append(phon)
    return pronunciations


def pairPronunciations(left, right):
    "Returns the pairs and the number of pronunciations left over."
    if len(left) != len(right):
        # repeated entries are not variants
        left = list(dict.fromkeys(left))
        right = list(dict.fromkeys(right))
    if len(left) == 1:
        left = left * len(right)
    elif len(right) == 1:
        right = right * len(left)
    return list(dict.fromkeys(zip(left, right))), abs(len(left) - len(right))


def loadP2PSample(compfname, encoding=None):
    fnames = compfname.split(":")
    assert len(fnames) == 2
    left = loadPronunciations(fnames[0], encoding)
    right = loadPronunciations(fnames[1], encoding)
    sample = []
    nUnpaired = 0
    for w in left:
        if w in right:
            pairs, nLeftOver = pairPronunciations(left[w], right[w])
            sample.extend(pairs)
            nUnpaired += nLeftOver
    nUnmatched = len(left.keys() ^ right.keys())
    if nUnmatched:
        print("%s: ignored %d words that are in only one of the lexicons" % (compfname, nUnmatched), file=sys.stderr)
    if nUnpaired:
        print("%s: ignored %d pronunciations that could not be paired" % (compfname, nUnpaired), file=sys.stderr)
    return sample


# ===========================================================================
def readApply(fname, encoding=None):
    for line in gOpenIn(fname, encoding):
        word = line.strip()
        left = tuple(word)
        yield word, left


def readApplyP2P(fname, encoding=None):
    for line in gOpenIn(fname, encoding):
        fields = line.split()
        if not fields:
            continue
        word = fields[0]
        left = tuple(fields[1:])
        yield word, left


def readApplyP2G(fname, encoding=None):
    for line in gOpenIn(fname, encoding):
        line = line.rstrip()
        fields = line.split("\t")
        if len(fields) == 1:
            word = fields[0]
            left = tuple(fields[0].split())
        elif len(fields) == 2:
            word = fields[0]
            left = tuple(fields[1].split())
        else:
            print("unknown format in file:  %s" % (line), file=sys.stderr)
            continue

        yield word, left


# ===========================================================================
class MemoryTranslator:
    def __init__(self, sample):
        self.memory = dict(sample)

    TranslationFailure = Translator.TranslationFailure

    def __call__(self, left):
        if left in self.memory:
            return self.memory[left]
        else:
            raise self.TranslationFailure()

    def reportStats(self, f):
        pass


# ===========================================================================
def mainTest(translator, testSample, options, output_file, encoding=None):
    if options.shouldTranspose:
        testSample = SequiturTool.transposeSample(testSample)
    from .Evaluation import Evaluator

    evaluator = Evaluator()
    evaluator.setSample(testSample)
    evaluator.verboseLog = output_file
    if options.test_segmental:
        supraSegmental = set([".", "'", '"'])

        def removeSupraSegmental(phon):
            return tuple(p for p in phon if p not in supraSegmental)

        evaluator.compareFilter = removeSupraSegmental
    if options.testResult:
        with openOut(options.testResult, encoding) as evaluator.resultFile:
            result = evaluator.evaluate(translator)
    else:
        result = evaluator.evaluate(translator)
    print(result)


def mainApply(translator, options, output_file, encoding=None):
    if options.phoneme_to_phoneme:
        words = readApplyP2P(options.applySample, encoding)
    elif options.shouldTranspose:
        words = readApplyP2G(options.applySample, encoding)
    else:
        words = readApply(options.applySample, encoding)

    if options.variants_mass or options.variants_number:
        wantVariants = True
        threshold = options.variants_mass or 1.0
        nVariantsLimit = options.variants_number or 1e9
    else:
        wantVariants = False

    for word, left in words:
        try:
            if wantVariants:
                totalPosterior = 0.0
                nVariants = 0
                nBest = translator.nBestInit(left)
                while totalPosterior < threshold and nVariants < nVariantsLimit:
                    try:
                        logLik, result = translator.nBestNext(nBest)
                    except StopIteration:
                        break
                    posterior = math.exp(logLik - nBest.logLikTotal)
                    print(
                        ("%s\t%d\t%f\t%s" % (word, nVariants, posterior, " ".join(result))),
                        file=output_file,
                    )
                    totalPosterior += posterior
                    nVariants += 1
            else:
                result = translator(left)
                print(("%s\t%s" % (word, " ".join(result))), file=output_file)
        except translator.TranslationFailure as exc:
            try:
                print('failed to convert "%s": %s' % (word, exc), file=sys.stderr)
            except:
                pass


def mainApplyWord(translator, options, output_file):
    word = options.applyWord
    if getattr(options, "phoneme_to_phoneme", None) or options.shouldTranspose:
        left = tuple(word.split())
    else:
        left = tuple(word)

    try:
        result = translator(left)
        print(("%s\t%s" % (word, " ".join(result))), file=output_file)
    except translator.TranslationFailure as exc:
        try:
            print('failed to convert "%s": %s' % (word, exc), file=sys.stderr)
        except:
            pass


def main(options, args):
    import locale

    encoding = options.encoding

    if options.phoneme_to_phoneme:
        def loadSample(fname): return loadP2PSample(fname, encoding)
    else:
        def loadSample(fname): return loadG2PSample(fname, encoding)

    # needed twice with --continuous-test, but a pipe can be read only once
    loadTestSample = functools.lru_cache(maxsize=None)(lambda: loadSample(options.testSample))

    enc = locale.getpreferredencoding()
    if hasattr(sys.stdout, "buffer"):
        log_stdout = codecs.getwriter(enc)(sys.stdout.buffer, errors="backslashreplace")
    else:
        log_stdout = codecs.getwriter(enc)(sys.stdout, errors="backslashreplace")

    if hasattr(sys.stderr, "buffer"):
        log_stderr = codecs.getwriter(enc)(sys.stderr.buffer, errors="backslashreplace")
    else:
        log_stderr = codecs.getwriter(enc)(sys.stderr, errors="backslashreplace")

    # the encoding relates to the lexicon, not the standard IO
    # log_stdout = (
    #    codecs.getwriter(options.encoding, errors="backslashreplace")(sys.stdout)
    #    if options.encoding
    #    else sys.stdout
    # )
    # log_stderr = (
    #    codecs.getwriter(options.encoding, errors="backslashreplace")(sys.stderr)
    #    if options.encoding
    #    else sys.stderr
    # )

    if options.fakeTranslator:
        sample = loadSample(options.fakeTranslator)
        if options.shouldTranspose:
            sample = SequiturTool.transposeSample(sample)
        translator = MemoryTranslator(sample)
        status = 0
    else:
        trainer = SequiturTool.Tool(options, loadSample, log_stdout, loadTestSample)
        model = trainer.procureModel()
        if not model:
            return 1
        # the best model so far is still used below
        status = 1 if trainer.trainingFailed or trainer.selfTestFailed else 0
        if options.testSample or options.applySample or options.applyWord:
            translator = Translator(model)
            if options.stack_limit:
                translator.setStackLimit(options.stack_limit)
        del model

    if options.testSample:
        mainTest(
            translator, loadTestSample(), options, log_stdout, encoding
        )
        translator.reportStats(log_stdout)

    if options.applySample:
        mainApply(translator, options, gOpenOut("-", encoding), encoding)
        translator.reportStats(log_stderr)

    if options.applyWord:
        mainApplyWord(translator, options, log_stdout)

    return status


# ===========================================================================
def cli():
    import optparse

    from . import tool

    optparser = optparse.OptionParser(
        usage="%prog [OPTION]...\n" + str(__doc__),
        version="%prog " + tool.packageVersion(),
    )
    tool.addOptions(optparser)
    SequiturTool.addTrainOptions(optparser)
    optparser.add_option(
        "-e",
        "--encoding",
        default="ISO-8859-15",
        help="use character set encoding ENC",
        metavar="ENC",
    )
    optparser.add_option(
        "-P",
        "--phoneme-to-phoneme",
        action="store_true",
        help="train/apply a phoneme-to-phoneme converter",
    )
    optparser.add_option(
        "--test-segmental",
        action="store_true",
        help="evaluate only at segmental level, i.e. do not count syllable boundaries and stress marks",
    )
    optparser.add_option(
        "-B",
        "--result",
        dest="testResult",
        help="store test result in table FILE (for use with bootlog or R)",
        metavar="FILE",
    )
    optparser.add_option(
        "-a",
        "--apply",
        dest="applySample",
        help="apply grapheme-to-phoneme conversion to words read from FILE",
        metavar="FILE",
    )
    optparser.add_option(
        "-w",
        "--word",
        dest="applyWord",
        help="apply grapheme-to-phoneme conversion to word",
        metavar="string",
    )
    optparser.add_option(
        "-V",
        "--variants-mass",
        type="float",
        help="generate pronunciation variants until \\sum_i p(var_i) >= Q (only effective with --apply)",
        metavar="Q",
    )
    optparser.add_option(
        "--variants-number",
        type="int",
        help="generate up to N pronunciation variants (only effective with --apply)",
        metavar="N",
    )
    optparser.add_option(
        "-f",
        "--fake",
        dest="fakeTranslator",
        help="use a translation memory (read from sample FILE) instead of a genuine"
        " model (use in combination with -x to evaluate two files against each other)",
        metavar="FILE",
    )
    optparser.add_option(
        "--stack-limit",
        type="int",
        help="limit size of search stack to N elements",
        metavar="N",
    )

    options, args = optparser.parse_args()
    args = [arg for arg in args if arg]  # scripts may pass empty variables
    if args:
        optparser.error("unexpected argument: %r (words to convert are given with --apply FILE)" % args[0])

    if options.fakeTranslator and options.applySample and (options.variants_mass or options.variants_number):
        optparser.error("--variants-mass and --variants-number need a model, they do not work with --fake")

    if options.fakeTranslator:
        samples = [options.fakeTranslator, options.testSample]
    else:
        samples = [options.trainSample, options.testSample]
        if options.trainSample or options.shouldSelfTest:
            samples.append(options.develSample)
    if options.phoneme_to_phoneme:
        samples = [fname for sample in samples if sample for fname in sample.split(":")]
    checkInputs(optparser, samples + [options.applySample])

    tool.run(main, options, args)


if __name__ == "__main__":
    cli()
