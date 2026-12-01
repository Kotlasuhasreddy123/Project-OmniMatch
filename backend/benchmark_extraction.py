"""Time warm rule extraction on fictional text; never a clinical accuracy score."""
import argparse
import json
import statistics
import time
from app.nlp.negex_pipeline import extract_entities, _get_compiled_patterns


def benchmark(iterations: int) -> dict:
    if not 1 <= iterations <= 100:
        raise ValueError('iterations must be between 1 and 100')
    scenarios = {
        'punctuated': 'Patient reports asthma and uses albuterol. No diabetes. Her father has stroke. ',
        'unpunctuated': 'patient reports asthma and uses albuterol no diabetes family history of stroke ',
    }
    _get_compiled_patterns()
    results = []
    for scenario, phrase in scenarios.items():
        for repeat in (5, 50, 100):
            note = phrase * repeat
            samples = []
            for _ in range(iterations):
                start = time.perf_counter()
                extract_entities(note)
                samples.append((time.perf_counter() - start) * 1000)
            results.append({'scenario': scenario, 'characters': len(note), 'iterations': iterations,
                            'mean_ms': round(statistics.mean(samples), 2), 'max_ms': round(max(samples), 2)})
    return {'model': 'rule-based extraction', 'warm': True, 'data': 'repeated fictional English text',
            'results': results, 'limitations': 'Not cold start, concurrent load, end-to-end latency, or clinical accuracy.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--iterations', type=int, default=4)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.iterations), indent=2))
