# Which models does OmniMatch use?

## 1. Speech: OpenAI Whisper small

The backend now defaults to the multilingual `small` checkpoint. `base` remains a faster, smaller option; existing installations must change their own WHISPER_MODEL setting to use small. OpenAI trained this model family on 680,000 hours of internet audio paired with transcripts across English and other languages. We download the published weights and run inference locally. We have not fine-tuned Whisper on our conversations, patient records or synthetic demo scripts. This is a general speech model, so medical names, accents and noisy recordings still need transcription review.

Word coloring is an aid to review, not proof that a transcription is correct. Each displayed score is associated with its individual occurrence only when all returned word tokens align with the transcript. If alignment fails, colors are withheld. Missing or invalid scores are shown without a color, and editing the transcript clears the old scores. Review the whole note, including uncolored and high-scoring words.

Source: [Whisper model card](https://github.com/openai/whisper/blob/main/model-card.md). The exact original recordings are not supplied as an OmniMatch dataset. A trained speech model is not evidence of accuracy on a particular clinic's recordings.

## 2. Study retrieval: all-MiniLM-L6-v2

The backend loads `sentence-transformers/all-MiniLM-L6-v2`, which produces 384-dimensional vectors. Its authors fine-tuned a pre-trained MiniLM encoder with a contrastive objective on more than one billion sentence pairs. Sources listed in the model card include Reddit conversation pairs, S2ORC scientific text, WikiAnswers, PAQ, Stack Exchange, MS MARCO and other question-answer and sentence datasets. These are broad text sources, not a verified patient-to-clinical-trial training set. We use the published model weights without additional training.

Source: [MiniLM model card and dataset table](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2). Indexing a study in Qdrant computes and stores embeddings; it does not train or fine-tune MiniLM. Qdrant is a database, not a trained medical model.

## 3. Clinical terms and context: programmed rules

The active extraction endpoint calls `backend/app/nlp/negex_pipeline.py`. It uses a medical vocabulary and regular expressions to identify terms, negation, family history and hypothetical statements. Although spaCy is an installed dependency, this active extractor does not load a trained spaCy medical NER model. Its confidence values are heuristics. Criterion checks and review-score arithmetic are also rules rather than learned diagnostic models.

Approval applies to an individual review entry, not every identical term in the note. The browser only creates an automatic transcript anchor when an approved term has exactly one whole-term occurrence. If a term is repeated, it omits the anchor rather than guessing which mention supports the patient's finding; the reviewer should consult the original note. Offsets use Unicode code points. These checks do not establish that an automatically found location is clinically correct, and explicit source-span review remains future work.

Older stored visits can contain anchors produced before the repeated-term check. They are retained but should not be assumed to identify the correct mention. The existing `human_verified` field records term approval in this workflow; it does not mean a person independently selected or checked the exact source span. The interface labels criterion links as automatic and asks the reviewer to inspect the original note and study criterion.

The core speech and embedding models are already trained by their publishers; six pinned transformer checkpoints support the optional research workflow. Our own pipeline needs representative evaluation and carefully reviewed improvements; it does not start as an untrained medical model. Whisper and MiniLM weights have not been fine-tuned. A separate synthetic-data assertion candidate was trained in the latest update; see [its exact data, parameters and results](MODEL_TRAINING_RESULTS.md). It is not connected to the live app. Fine-tuning requires a defined task, licensed/consented data, independent labels and a held-out evaluation set. The three fictional catalog studies and our synthetic scripts do not establish broad medical coverage.

## What we checked and fixed

Run `python backend/evaluate_context.py` from the repository root. It uses only Python's standard library and the real extraction module. The fixtures contain 69 synthetic text examples and 72 expected target-term/context checks. Before corrections, 70/72 passed. After preserving specific diabetes terms and retaining hypothetical/confirmed mentions separately, 72/72 pass. The baseline and result JSON files under `docs/` include dataset and source hashes.

These are development regression results on known vocabulary, not an independent clinical test set. This metric checks whether an expected term/context combination is present. It does not measure all false positive entities, NER F1, audio word error rate, trial-retrieval relevance, eligibility correctness, or medication/disease prediction. It was used to fix the rules, so it must not be presented as unseen evaluation performance.

The older 100-transcript synthetic development benchmark first improved from 29.7% to 70.3% negation recall. The current terminology and subject-scope update improves recall to 82.3%, precision to 87.8% and F1 to 85.0% under its existing procedure. It remains below its 95% target. The strict expected-failure test records that gap rather than counting it as a pass. See [the validation and training plan](VALIDATION_AND_TRAINING_PLAN.md) for the separate results and next steps.

## Other code and the new candidate

The newly trained TF-IDF/logistic regression candidate classifies an already supplied term span as affirmed, family or negated. Its internal record-separated test scored 54/60 (90%), with only one family-history example. It does not discover entities and is not eligible for deployment. The unused `biobert_v3.py` wrapper actually names `cross-encoder/nli-MiniLM2-L6-H768`, not BioBERT; its description has been corrected. The live route does not use the standalone NegEx/NegBio-inspired/ensemble variants. Published research scores are not measured results for those implementations.

## Optional transformer understanding and RAG

The separate `/research` workflow now supports pinned medical DeBERTa NER, MiniLM NLI context review, DistilBERT general wording tone, and retrieval-augmented generation using BM25, dense MiniLM embeddings, a BERT-family cross-encoder and FLAN-T5 small. These are publisher-trained checkpoints, not new local fine-tuning. It is disabled until the local owner installs/caches the weights and sets `ADVANCED_NLP_ENABLED=true`. The default extraction route remains unchanged. See [advanced setup and measured limits](ADVANCED_NLP_AND_RAG.md). The earlier `biobert_v3.py` wrapper remains unused; the new NLI service calls the checkpoint directly with full natural-language hypothesis pairs.

## Current terminology and speech comparison

The active English dictionary now includes 30,995 unambiguous variants and twenty ambiguous aliases from a pinned CC0 Human Disease Ontology snapshot. Ambiguous terms carry review notes and remain pending. This is terminology grounding, not learned diagnostic ability. On eight single-voice synthetic notes totaling ninety reference words, Whisper base made eight edits and small made three (8.9% versus 3.3% word error). This known development assessment does not establish real clinical speech accuracy. See [the accuracy update and evidence](ACCURACY_UPGRADE.md).

## What remains before medical claims

Use consented/synthetic recordings with independently prepared transcripts to measure speech word error rate. Use independently annotated conversations to measure entity precision/recall/F1 and context errors. Use reviewed patient-study pairs to measure retrieval recall at k. Keep development and held-out sets separate by patient and source. Only fine-tune after a baseline and rights to the data are established, then compare both models on a locked evaluation set. Do not adjust model weights on the evaluation examples to reach a target percentage.

Whisper can detect multiple speech languages, but the current term vocabulary and rules are English. Multilingual speech support does not make the entire application multilingual. This repository remains for synthetic-data research demonstrations.
