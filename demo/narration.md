# Cognexa demo video: narration script

This is the voice-over for the automated demo video (`demo/make_video.py`). It is written for one
narrator at a calm, formal pace of about 140 words per minute. Each scene lasts at least as long as
its narration plus one second, so a slower human reading only makes that scene hold a little longer.

**How the pipeline reads this file:** every `## <number> · <title>` heading starts a scene. Plain
paragraphs under it are spoken. Lines starting with `Offline:` are spoken only when the video is
recorded without real AI keys (mock answers); lines starting with `Live:` only when real keys are
configured. Lines in italics (`_..._`) are notes for the reader and are never spoken.

**Re-recording in a human voice:** record one WAV file per scene (mono or stereo, any sample rate),
name them `01.wav` … `12.wav`, put them in `demo/voice/`, and run
`uv run --project apps/api python demo/make_video.py --voice-dir demo/voice`. The recorder then
holds each scene for the length of your recording instead of the synthetic voice.

## 1 · Title

_On screen: the title card._

Students rarely ask about the concept they are actually missing. They describe a symptom, and a plain search tool answers the words they typed instead of the gap underneath. Cognexa is a tutor designed to find that gap.

## 2 · Landing page

_On screen: the landing page, the failure case, then the five-step pipeline._

This is the Cognexa landing page. Its first example is the failure case. A student whose recursive function overflows never uses the word stack, so similarity search returns notes about recursion and misses the call stack. Cognexa maps the question onto a graph of sixty-nine data structures and algorithms concepts instead, and the pipeline below shows the five steps it follows.

## 3 · Sign in

_On screen: the sign-in page; the password is typed off screen._

We sign in as Riya Sharma, a demo student. Her account has ten days of quiz history. She is strong in the programming foundations, but has struggled with recursion and tree traversals.

## 4 · Tutor

_On screen: the question is typed, the live trace appears, then the quick check and the answer._

In the tutor, Riya asks why her recursive function crashes with a recursion depth error for big inputs. The question never mentions the stack. The live trace shows the classifier matching Recursion, then walking the prerequisite edges, which brings in Function Calls and the Call Stack, marked as weak for Riya. Because that prerequisite is weak, the tutor first asks a short quick check, and then answers from the course notes, citing the concepts it used.

Offline: In this offline recording, no language model is called; the answer is assembled directly from the retrieved notes.

Live: The answer is written by the language model, using only the retrieved notes.

## 5 · Why this answer?

_On screen: the "Why this answer?" panel: matched concepts, the traversed graph, the chunks used._

The Why this answer panel makes the retrieval inspectable. It lists the matched concepts with the classifier's confidence, draws the traversed subgraph with the Call Stack reached through a prerequisite edge, and shows the exact note chunks that were placed in the context, together with the model and the token counts.

## 6 · GraphRAG versus plain RAG

_On screen: an administrator's compare view on the same question._

Signed in as an administrator, we run the same question through both retrieval modes side by side. Both use the same notes and the same token budget. GraphRAG brings in the Call Stack notes through the prerequisite edge. The plain similarity baseline retrieves notes on recursion and functions, but no Call Stack content. The offline evaluation measures exactly this difference across the full test set.

## 7 · Concept quiz

_On screen: a Recursion quiz; two answers are wrong on purpose; the results screen._

Back as Riya, she practises Recursion with a concept quiz. The questions start easy and get harder, and each answer is graded immediately, so the student sees at once whether it was right and why. Multiple choice, true or false, code output and short written answers are all supported. We answer the last two, hardest questions wrong on purpose. The feedback explains what was missed, and the mastery model lowers Riya's Recursion score. The results screen summarises the score and reports a weak prerequisite: the mistakes point back to the Call Stack.

## 8 · Next best step

_On screen: the dashboard's "Next best step" card with its reason and path._

On the dashboard, the Next best step card recommends Function Calls and the Call Stack, and it states the reason: Riya has struggled with recursion, which builds on the call stack. This is rule R1, root-cause repair. The recommender walks prerequisite edges backwards from a weak concept to the first gap whose own prerequisites are mastered. No trained model is involved, so every recommendation can be explained.

## 9 · Knowledge map

_On screen: the knowledge map, the foundations cluster, the Call Stack drawer._

The knowledge map draws the same graph, with prerequisites above the concepts that build on them, coloured by Riya's mastery. In the foundations cluster, the strong concepts stand apart from the weak chain. Selecting Function Calls and the Call Stack opens its details, with her mastery and a link to study it.

## 10 · Admin console

_On screen: the moderation queue, then the proposal review queue._

Administrators keep the content trustworthy. Reported answers arrive in the moderation queue, where a reviewer can resolve them, correct the notes, or clear the cached answer. In the proposal queue, an edge suggested by the language model, from the Call Stack to Depth-First Search, waits with its rationale and confidence. Nothing enters the graph until a person approves it.

## 11 · How it works

_On screen: the How it works page and its five-step pipeline._

The How it works page summarises the pipeline in five steps. Ask, classify the question into concepts, traverse the prerequisite graph, gather the notes, and answer only from that material. The same graph also drives the recommender.

## 12 · Closing

_On screen: the closing card._

Phase One delivered a working prototype on a pre-seeded data structures and algorithms dataset: the concept graph, the GraphRAG tutor, quizzes, mastery and the rule-based recommender, with the automated tests passing. Phase Two connects live AI providers, deploys the system, runs the real-model evaluation, and conducts the user study. Thank you for watching.
