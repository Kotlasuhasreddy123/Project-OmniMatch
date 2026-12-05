import Link from "next/link";
export default function GuidePage() {
  return (
    <article className="mx-auto max-w-3xl space-y-7">
      <p className="eyebrow">YOUR RESEARCH WORKSPACE</p>
      <h1 className="text-3xl font-semibold tracking-tight">
        Set up and use OmniMatch
      </h1>
      <section id="about" className="rounded-2xl border border-teal-100 bg-teal-50 p-6">
        <h2 className="text-2xl font-semibold">About OmniMatch</h2>
        <p className="mt-4 leading-7">OmniMatch helps a research reviewer organize information from a fictional visit and find possible studies to check later. A research coordinator or clinician remains responsible for reviewing the visit and each study’s current protocol. Our goal is to make this review easier to follow; we have not established how much time it saves in clinical practice.</p>
        <p className="mt-3 leading-7">The public website provides a preview with invented examples. Recording, processing, and saved visits run in a separately installed local application. The project is for synthetic patient data and does not diagnose, prescribe, forecast disease, or confirm study eligibility.</p>
      </section>
      <section id="how-it-works" className="rounded-2xl bg-white p-6">
        <h2 className="text-2xl font-semibold">How a visit becomes a study suggestion</h2>
        <ol className="mt-4 list-decimal space-y-3 pl-5 leading-7">
          <li><strong>Capture:</strong> Enter a fictional patient label and grant consent before recording, or enter a written visit note.</li>
          <li><strong>Check the words:</strong> Whisper converts audio to text. A person reviews and corrects the transcript.</li>
          <li><strong>Approve the details:</strong> English vocabulary and context rules identify possible terms, denials and family-history mentions. Only approved patient-context terms go to matching.</li>
          <li><strong>Find possible studies:</strong> A pretrained text encoder compares terms with indexed study text. Simple rules check available criteria. A background job sends results to the inbox.</li>
          <li><strong>Review:</strong> Open a suggestion to see the recorded evidence, possible exclusions and information still needed. Check the original study source and protocol.</li>
        </ol>
      </section>
      <section id="review-score" className="rounded-2xl border border-slate-200 bg-white p-6">
        <h2 className="text-2xl font-semibold">How the review ranking works</h2>
        <p className="mt-4 leading-7">The score is a rule-based way to order suggestions, not a diagnosis, prediction, probability of enrollment or proof that a criterion is satisfied. It combines a text-similarity signal with simple checks against the available inclusion and exclusion rules. A matched exclusion is a possible concern, not a confirmed disqualification.</p>
        <ul className="mt-4 list-disc space-y-2 pl-5 leading-7">
          <li>Text similarity contributes up to 35 points after its value is limited to the 0–1 range.</li>
          <li>When inclusion rules are available, the share marked met among rules other than unknown contributes up to 45 points. A missing rule remains in that denominator; an unknown rule is excluded.</li>
          <li>Each matched exclusion subtracts 5 points, up to 20 points. A person must check whether that exclusion actually applies.</li>
          <li>If no inclusion rules were parsed, the score uses similarity and any matched exclusions; it has no inclusion component. The final score is limited to 0–100.</li>
        </ul>
        <p className="mt-4 leading-7">For example, similarity of 0.8 contributes 28 points. If two of three counted inclusion checks are met, they contribute 30 points; one potential exclusion subtracts 5. The resulting review score is 53 out of 100. This is an illustration of the formula, not a chance of enrollment. Unknown and missing details require follow-up.</p>
        <p className="mt-3 leading-7">Open “Why was this study suggested?” for recorded term-to-criterion links and the saved score explanation. Existing saved visits keep the score produced when they were processed; the current calculation applies to new matching runs. The separate paper search does not feed those papers into the score. The explanation is not SHAP, and a high score can still contain errors or important missing information.</p>
      </section>
      <section id="study-data">
        <h2 className="text-2xl font-semibold">Understand the data</h2>
        <p className="mt-4 leading-7">
          Use fictional patient details. Sample studies exercise the software
          workflow. A study suggestion requires a person to verify its criteria
          and current recruitment information. The review score helps order
          suggestions; it is not a probability of enrollment.
          The bundled study records are fictional. They are not past patient
          cases or forecasts. For registry-backed records, check each study’s
          listed locations and eligibility rules; a suggested study does not
          establish citizenship, travel or enrollment eligibility.
        </p>
      </section>
      <section id="models" className="rounded-2xl bg-white p-6">
        <h2 className="text-2xl font-semibold">Which models are running?</h2>
        <dl className="mt-5 space-y-5">
          <div>
            <dt className="font-semibold">Speech → Whisper, configured model size</dt>
            <dd className="mt-1 leading-7 text-gray-600">
              OpenAI trained this model family on 680,000 hours of audio and
              transcripts. We use its published weights locally. Your
              administrator can change the Whisper size in configuration. New installations default to small. The base model may run faster but may make more transcription errors.
            </dd>
          </div>
          <div>
            <dt className="font-semibold">Study search → all-MiniLM-L6-v2</dt>
            <dd className="mt-1 leading-7 text-gray-600">
              A pretrained text encoder fine-tuned by its authors on over one
              billion sentence pairs, including scientific text and
              question-answer data. It compares text in 384 dimensions. Indexing
              studies does not retrain it.
            </dd>
          </div>
          <div>
            <dt className="font-semibold">
              Medical terms and criteria → programmed rules
            </dt>
            <dd className="mt-1 leading-7 text-gray-600">
              Our active extractor uses vocabulary and context patterns. It does
              not load a trained spaCy medical model. Human approval remains
              part of the workflow.
            </dd>
          </div>
        </dl>
        <p className="mt-5 text-sm leading-6 text-gray-600">
          We trained a separate experimental context classifier on synthetic
          annotations; it is not active in the visit pipeline. The optional
          Research workspace adds pretrained medical NER, context review and
          source-grounded answers. None of these results establish accuracy
          across all medical specialties or languages.
        </p>
        <a
          className="mt-4 inline-block text-teal-800 underline"
          href="https://github.com/Kotlasuhasreddy123/Project-OmniMatch/blob/main/docs/MODELS_AND_DATA.md"
        >
          Read the original training sources and our evaluation results →
        </a>
      </section>
      <section>
        <h2 className="text-2xl font-semibold">Try the workflow</h2>
        <ol className="mt-4 list-decimal space-y-3 pl-5">
          <li>Enter a fictional patient ID such as MIKE-01, then grant consent before recording.</li>
          <li>Speak a fictional medical history and check the transcript.</li>
          <li>Approve or reject each extracted term.</li>
          <li>Complete the visit and open the inbox.</li>
          <li>
            Use the visual overview to compare suggestions, then open a visit to
            inspect evidence and missing information.
          </li>
          <li>For later information, start another visit with the same patient label. History keeps each visit separate, including visits on the same day.</li>
          <li>After reviewing a visit, archive it to clear the inbox. The saved record stays in history and can be restored.</li>
        </ol>
      </section>
      <section>
        <h2 className="text-2xl font-semibold">Install it on your computer</h2>
        <p className="mt-4 leading-7">
          Run the app, models and database locally with Docker. No AWS account
          or paid API key is required. The first build downloads the published
          model weights.
        </p>
        <a
          className="mt-4 inline-block text-teal-800 underline"
          href="https://github.com/Kotlasuhasreddy123/Project-OmniMatch/blob/main/docs/INSTALL_ON_YOUR_COMPUTER.md"
        >
          Windows, macOS and Linux installation guide →
        </a>
      </section>
      <section className="rounded-2xl border border-gray-200 bg-white p-6" aria-labelledby="help-heading">
        <h2 id="help-heading" className="text-2xl font-semibold">When something does not work</h2>
        <dl className="mt-4 space-y-4 leading-7">
          <div><dt className="font-semibold">The visit page will not open</dt><dd>Start Docker Desktop and wait for the application services to become healthy. Open the local address from your installation guide; the public website does not run your saved visits.</dd></div>
          <div><dt className="font-semibold">I cannot sign in</dt><dd>Check that your email has been approved and that you are using the same account. If your session has expired, sign in again with a new email code.</dd></div>
          <div><dt className="font-semibold">Recording is unavailable</dt><dd>Confirm consent and check your browser microphone permission. You can use a fictional written note if the microphone is unavailable.</dd></div>
          <div><dt className="font-semibold">My visit is taking a long time</dt><dd>Open the inbox and check Visits being processed. The app retries temporary failures. If processing stops after several attempts, select Retry this visit. A delay or an empty result does not mean no suitable study exists.</dd></div>
          <div><dt className="font-semibold">My history is missing a visit</dt><dd>Use the same account and exact patient ID. A visit appears in history after its reviewed findings are submitted and processed; recording alone does not save it.</dd></div>
        </dl>
      </section>
      <Link
        className="inline-block rounded-full bg-teal-700 px-6 py-3 text-white"
        href="/session"
      >
        Start a visit →
      </Link>
    </article>
  );
}
