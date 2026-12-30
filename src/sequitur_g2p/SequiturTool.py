__author__ = "Maximilian Bisani"
__version__ = "$LastChangedRevision: 1691 $"
__date__ = "$LastChangedDate: 2011-08-03 15:38:08 +0200 (Wed, 03 Aug 2011) $"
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

import ast
import math
import optparse
import os.path
import random
import sys
from collections import defaultdict

import numpy as num

from .Evaluation import Evaluator
from .modelio import Pickled, checkWritable, loadModel, saveModel
from .sequitur import (
    DefaultDiscountAdjuster,
    EagerDiscountAdjuster,
    FixedDiscounts,
    ModelTemplate,
    Sequitur,
    StaticDiscounts,
    Translator,
)
from .tool import UsageError


class OnlineTester(Pickled):
    def __init__(self, name, sample):
        self.name = name
        self.evaluator = Evaluator()
        self.evaluator.setSample(sample)

    def __call__(self, log, context, model):
        translator = Translator(model)
        result = self.evaluator.evaluate(translator)
        print(
            "ER %s: string errors %s    symbol errors %s" % (self.name, result.stringError, result.symbolError),
            file=log,
        )


def transposeSample(sample):
    return [(right, left) for left, right in sample]


DEFAULT_SEED = 1


def partition_sample(sample, portion=0.1, seed=DEFAULT_SEED):
    "The result depends only on the arguments, not on the order of the sample."
    train_sample = []
    devel_sample = []
    j = 0
    for i, s in enumerate(group_by_orth(sample, seed)):
        if j / (i + 1) < portion:
            for value in s[1]:
                devel_sample.append((s[0], value))
            j += 1
        else:
            for value in s[1]:
                train_sample.append((s[0], value))
    return train_sample, devel_sample


def group_by_orth(sample, seed=DEFAULT_SEED):
    mapping = defaultdict(list)
    for s in sample:
        mapping[s[0]].append(s[1])
    # Only random() is guaranteed to give the same numbers in every version of
    # Python, shuffle() is not. An integer seed would lose its sign.
    rng = random.Random(str(seed))
    order = {s: rng.random() for s in sorted(mapping)}
    for s in sorted(order, key=order.get):
        # the order of the training sample affects the model
        yield s, sorted(mapping[s])


class Tool:
    def __init__(self, options, loadSample, log=sys.stdout, loadTestSample=None):
        self.options = options
        self.loadSample = loadSample
        self.loadTestSample = loadTestSample or (lambda: loadSample(options.testSample))
        self.log = log
        self.develSample = []
        self.trainingFailed = False
        self.selfTestFailed = False

    def loadSamples(self):
        self.trainSample = self.loadSample(self.options.trainSample)
        if not self.options.develSample:
            self.develSample = []
        elif self.options.develSample.endswith("%"):
            portion = float(self.options.develSample.rstrip("% ")) / 100.0
            # programs with their own options may not know the seed
            seed = getattr(self.options, "seed", DEFAULT_SEED)
            self.trainSample, self.develSample = partition_sample(self.trainSample, portion, seed)
            print("devel sample: %s of the training data, seed %s" % (self.options.develSample, seed), file=self.log)
        else:
            self.develSample = self.loadSample(self.options.develSample)
        print(
            "training sample: %d + %d devel" % (len(self.trainSample), len(self.develSample)),
            file=self.log,
        )

    def trainModel(self, initialModel):
        self.loadSamples()
        if len(self.trainSample) == 0:
            if self.options.develSample and self.options.develSample.endswith("%") and self.develSample:
                raise UsageError("no training data is left after --devel %s" % self.options.develSample)
            raise UsageError("the training sample is empty: %s" % self.options.trainSample)
        compiledTrainSample = self.sequitur.compileSample(self.trainSample)
        compiledDevelSample = self.sequitur.compileSample(self.develSample)
        del self.trainSample

        if self.options.fixed_discount:
            discount = num.array(self.options.fixed_discount)
        else:
            discount = None

        template = ModelTemplate(self.sequitur)
        if self.options.fixed_discount:
            template.DiscountAdjustmentStrategy = FixedDiscounts(discount)
        elif self.develSample:
            if self.options.eager_discount_adjustment:
                template.DiscountAdjustmentStrategy = EagerDiscountAdjuster
            else:
                template.DiscountAdjustmentStrategy = DefaultDiscountAdjuster
        else:
            template.DiscountAdjustmentStrategy = StaticDiscounts

        if self.options.lengthConstraints:
            template.setSizeTemplates(parseSizeConstraints(self.options.lengthConstraints))
        template.allowEmergenceOfNewMultigrams(not bool(self.options.shouldSuppressNewMultigrams))
        template.useMaximumApproximation(bool(self.options.viterbi))

        if self.options.minIterations > self.options.maxIterations:
            print(
                "invalid limits on number of iterations %d > %d"
                % (self.options.minIterations, self.options.maxIterations),
                file=self.log,
            )
            return
        template.minIterations = self.options.minIterations
        template.maxIterations = self.options.maxIterations
        if self.options.checkpoint and self.options.newModelFile:
            template.checkpointInterval = 8 * 60 * 60
            base, ext = os.path.splitext(self.options.newModelFile)
            template.checkpointFile = base.replace("%", "%%") + "-cp%d" + ext.replace("%", "%%")

        if self.options.shouldWipeModel:
            initialModel.wipeOut(template.nPossibleMultigrams())

        if self.options.shouldTestContinuously:
            if self.develSample:
                template.observers.append(OnlineTester("devel", self.develSample))
            if self.options.testSample:
                template.observers.append(OnlineTester("test", self.loadTestSample()))

        estimationContext = template.makeContext(compiledTrainSample, compiledDevelSample, initialModel)
        del initialModel

        estimationContext.log = self.log
        if self.options.shouldInitializeWithCounts:
            template.initializeWithOverlappingCounts(estimationContext)
        template.run(estimationContext)
        self.trainingFailed = estimationContext.isFailed
        return estimationContext.bestModel

    def checkOptions(self):
        "Find mistakes before the training starts, not after hours."
        if not self.options.resume_from_checkpoint and not self.options.modelFile:
            if self.options.shouldRampUp:
                raise UsageError("--ramp-up needs a model, use --model or --resume-from-checkpoint")
            if self.options.shouldWipeModel and self.options.trainSample:
                raise UsageError("--wipe-out needs a model, use --model or --resume-from-checkpoint")
        if self.options.shouldSelfTest:
            if not self.options.develSample:
                raise UsageError("cannot do --self-test without --devel sample")
            if self.options.develSample.endswith("%") and not self.options.trainSample:
                raise UsageError("cannot do --self-test, --devel N% needs --train")
        if self.options.trainSample and self.options.lengthConstraints:
            parseSizeConstraints(self.options.lengthConstraints)

    def procureModel(self):
        self.checkOptions()

        if self.options.newModelFile:
            try:
                checkWritable(self.options.newModelFile)  # better now than after the training
            except OSError as exc:
                print("cannot write the model: %s" % exc, file=sys.stderr)
                return

        if self.options.resume_from_checkpoint:
            context = ModelTemplate.resumeContext(self.options.resume_from_checkpoint, self.log)
            self.trainingFailed = context.isFailed
            model = context.bestModel
            if model:
                self.sequitur = model.sequitur
        elif self.options.modelFile:
            model = loadModel(self.options.modelFile)
            self.sequitur = model.sequitur
        else:
            self.sequitur = Sequitur()
            model = None

        # Usually the original command is repeated with --resume-from-checkpoint added. Ramping up or
        # wiping out was then done before the checkpoint. Without --model the resumed model is meant.
        isTrained = (
            self.options.resume_from_checkpoint
            and self.options.trainSample
            and (
                getattr(self.options, "modelFile", None)
                or not (self.options.shouldRampUp or self.options.shouldWipeModel)
            )
        )
        if isTrained and not self.trainingFailed:
            print(
                "the resumed training is complete, not training or ramping up again; "
                "--train and the training options of this command are not used",
                file=self.log,
            )

        # do not build on a resumed training that was not completed
        if not self.trainingFailed and not isTrained:
            if self.options.shouldRampUp:
                model.rampUp()

            if self.options.trainSample:
                model = self.trainModel(model)
                if not model:
                    print("failed to estimate or load model", file=self.log)

        if not model:
            if self.trainingFailed:
                print("error: training was not completed, no model was written", file=sys.stderr)
            if self.trainingFailed or self.options.trainSample:
                return
            raise UsageError("there is no model, use --model or --train")

        #       model.sequenceModel.showMostProbable(sys.stdout, model.sequitur.symbol, limit=250)

        if self.options.shouldTranspose:
            model.transpose()

        if self.options.newModelFile:
            oldSize, newSize = model.strip()
            saveModel(model, self.options.newModelFile)
            print(
                "stripped number of multigrams from %d to %d" % (oldSize, newSize),
                file=self.log,
            )

        if self.trainingFailed:
            if self.options.newModelFile:
                outcome = "the best model so far was written to %s" % self.options.newModelFile
            else:
                outcome = "no model was written"
            print("error: training was not completed, %s" % outcome, file=sys.stderr)

        if self.options.shouldSelfTest:
            if not self.develSample and self.options.develSample:
                if not self.options.develSample.endswith("%"):
                    self.develSample = self.loadSample(self.options.develSample)
                elif self.options.resume_from_checkpoint and self.options.trainSample:
                    print(
                        "warning: the devel sample is the held-out one only if --train, --devel and --seed "
                        "are the same as before the checkpoint",
                        file=self.log,
                    )
                    self.loadSamples()
            print(
                "warning: --self-test does not treat pronunciation variants correctly",
                file=self.log,
            )
            if not self.develSample:
                self.selfTestFailed = True
                print("error: cannot do --self-test, the devel sample is empty", file=sys.stderr)
            else:
                translator = Translator(model)
                evaluator = Evaluator()
                sample = transposeSample(self.develSample) if self.options.shouldTranspose else self.develSample
                evaluator.setSample(sample)
                evaluator.verboseLog = self.log
                result = evaluator.evaluate(translator)
                print(result, file=self.log)

        return model


def procureModel(options, loadSample, log=sys.stdout, loadTestSample=None):
    tool = Tool(options, loadSample, log, loadTestSample)
    return tool.procureModel()


MAXIMUM_MULTIGRAM_LENGTH = 8  # Multigram::maximumLength in Multigram.hh


def parseSizeConstraints(text):
    """
    Accepts ranges or a list of sizes, and returns a list of sizes:
    "0,1,0,1" and "[0:1,1:0,1:1]" mean the same
    """
    spec = text.strip()
    isList = spec.startswith("[") and spec.endswith("]")
    try:
        if isList:
            sizes = [tuple(map(int, size.split(":"))) for size in spec[1:-1].split(",")]
            ranges = [(left, left, right, right) for left, right in sizes]
        else:
            l1, l2, r1, r2 = map(int, spec.split(","))
            ranges = [(l1, l2, r1, r2)]
    except ValueError:
        raise UsageError("--size-constraints must be l1,l2,r1,r2 or a list like [1:1,0:1], not %r" % text)
    for l1, l2, r1, r2 in ranges:
        if not (0 <= l1 <= l2 <= MAXIMUM_MULTIGRAM_LENGTH and 0 <= r1 <= r2 <= MAXIMUM_MULTIGRAM_LENGTH):
            raise UsageError(
                "--size-constraints must be from 0 to %d%s, not %r"
                % (MAXIMUM_MULTIGRAM_LENGTH, "" if isList else ", and l1 <= l2 and r1 <= r2", text)
            )
        if l2 == 0 and r2 == 0:
            raise UsageError("--size-constraints must not ask for multigrams without any symbols: %r" % text)
    if not isList:
        sizes = [(l, r) for l in range(l1, l2 + 1) for r in range(r1, r2 + 1) if l > 0 or r > 0]
    return sizes


def parseDiscount(text):
    """
    Accepts one value, or a list with one value per model order:
    "0.1", "0.1,0.2" or "[0.1, 0.2]"
    """
    try:
        values = ast.literal_eval(text.strip())
        if not isinstance(values, (list, tuple)):
            values = [values]
        values = [float(v) for v in values]
    except (ValueError, TypeError, SyntaxError):
        raise ValueError("not a number or a list of numbers: %r" % text)
    if not values or not all(math.isfinite(v) and v >= 0.0 for v in values):
        raise ValueError("discounts must be finite and not negative: %r" % text)
    return values


def storeDiscount(option, opt, value, parser):
    try:
        setattr(parser.values, option.dest, parseDiscount(value))
    except ValueError as exc:
        raise optparse.OptionValueError("option %s: %s" % (opt, exc))


def addTrainOptions(optparser):
    optparser.add_option(
        "-t",
        "--train",
        dest="trainSample",
        help="read training sample from FILE",
        metavar="FILE",
    )
    optparser.add_option(
        "-d",
        "--devel",
        dest="develSample",
        help="read held-out training sample from FILE or use N% of the training data",
        metavar="FILE / N%",
    )
    optparser.add_option(
        "--seed",
        type="int",
        default=DEFAULT_SEED,
        help="choose the held-out words of --devel N% depending on the number SEED; "
        "the same SEED always gives the same words (default: %default)",
        metavar="SEED",
    )
    optparser.add_option(
        "-x",
        "--test",
        dest="testSample",
        help="read test sample from FILE",
        metavar="FILE",
    )
    optparser.add_option(
        "--checkpoint",
        action="store_true",
        help="save state of training in regular time intervals"
        ". The name of the checkpoint file is derived from --write-model.",
    )
    optparser.add_option(
        "--resume-from-checkpoint",
        help="load checkpoint FILE and continue training with the samples and settings stored in it. "
        "The original command can be repeated with this option added: --model is ignored, and --train "
        "does not start another training. To build the next model on the resumed one, use --train with "
        "--ramp-up or --wipe-out, but without --model.",
        metavar="FILE",
    )
    optparser.add_option(
        "-T",
        "--transpose",
        dest="shouldTranspose",
        action="store_true",
        help="Transpose model, i.e. do phoneme-to-grapheme conversion",
    )
    optparser.add_option("-m", "--model", dest="modelFile", help="read model from FILE", metavar="FILE")
    optparser.add_option(
        "-n",
        "--write-model",
        dest="newModelFile",
        help="write model to FILE",
        metavar="FILE",
    )
    optparser.add_option(
        "--continuous-test",
        dest="shouldTestContinuously",
        action="store_true",
        help="report error rates on development and test set in each iteration",
    )
    optparser.add_option(
        "-S",
        "--self-test",
        dest="shouldSelfTest",
        action="store_true",
        help="apply model to development set and report error rates",
    )
    optparser.add_option(
        "-s",
        "--size-constraints",
        dest="lengthConstraints",
        help="multigrams must have l1 ... l2 left-symbols and r1 ... r2 right-symbols, at most %d each; "
        "or list the allowed sizes as left:right, e.g. [1:1,0:1]" % MAXIMUM_MULTIGRAM_LENGTH,
        metavar="l1,l2,r1,r2",
    )
    optparser.add_option(
        "-E",
        "--no-emergence",
        dest="shouldSuppressNewMultigrams",
        action="store_true",
        help="do not allow new joint-multigrams to be added to the model",
    )
    optparser.add_option(
        "--viterbi",
        action="store_true",
        help="estimate model using maximum approximation rather than true EM",
    )
    optparser.add_option(
        "-r",
        "--ramp-up",
        dest="shouldRampUp",
        action="store_true",
        help="ramp up the model",
    )
    optparser.add_option(
        "-W",
        "--wipe-out",
        dest="shouldWipeModel",
        action="store_true",
        help="wipe out probabilities, retain only model structure",
    )
    optparser.add_option(
        "-C",
        "--initialize-with-counts",
        dest="shouldInitializeWithCounts",
        action="store_true",
        help="estimate probabilities from overlapping occurence counts in first iteration",
    )
    optparser.add_option(
        "-i",
        "--min-iterations",
        dest="minIterations",
        type="int",
        default=ModelTemplate.minIterations,
        help="minimum number of EM iterations during training",
    )
    optparser.add_option(
        "-I",
        "--max-iterations",
        dest="maxIterations",
        type="int",
        default=ModelTemplate.maxIterations,
        help="maximum number of EM iterations during training",
    )
    optparser.add_option(
        "--eager-discount-adjustment",
        action="store_true",
        help="re-adjust discounts in each iteration",
    )
    optparser.add_option(
        "--fixed-discount",
        dest="fixed_discount",
        type="string",
        action="callback",
        callback=storeDiscount,
        help="set discount to D and keep it fixed; D is a number or a comma-separated list with one number per order",
        metavar="D",
    )
