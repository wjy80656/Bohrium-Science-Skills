"""Small, offline JSON tools. Run `python kit.py CASE RESULT` for final structural checks."""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path


def check(test, detail):
    if not test:
        raise ValueError(detail)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def fold(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def index(rows, label):
    check(isinstance(rows, list), f'{label}: expected an array')
    out = {}
    for row in rows:
        key = row['id']
        check(text(key) and key not in out, f'{label}: missing or repeated id {key!r}')
        out[key] = row
    return out


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        check(key not in result, f'duplicate JSON key: {key}')
        result[key] = value
    return result


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique_keys,
                      parse_constant=lambda s: check(False, 'non-finite '+s))


def main(fn):
    cli = argparse.ArgumentParser(description=fn.__doc__)
    cli.add_argument('input', type=Path)
    cli.add_argument('report', type=Path)
    args = cli.parse_args()
    try:
        check(args.input.resolve() != args.report.resolve(), 'choose a separate report path')
        spec = read(args.input)
        result = fn(spec)
        encoded = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        args.report.write_text(encoded+'\n', encoding='utf-8')
        print(json.dumps(result['summary'], ensure_ascii=True))
    except (OSError, KeyError, AttributeError, TypeError, IndexError, ValueError, OverflowError) as exc:
        sys.exit(f'No new report. Check input and output paths: {exc}')


def validate(case, result):
    """Only enforce machine-readable requirements. Never infer keys from prose."""
    check('case_id' in case and case['case_id'] == result['case_id'] and
          type(case['case_id']) is type(result['case_id']), 'case_id mismatch')
    contract = case['output_contract']
    def walk(schema, obj, path):
        if not isinstance(schema, dict):
            return
        types = {'object':dict, 'array':list, 'string':str, 'integer':int, 'boolean':bool,
                 'number':(float, int), 'null':type(None)}
        kind = schema.get('type')
        if text(kind) and kind in types:
            check(isinstance(obj, types[kind]) and not (type(obj) is bool and kind in ('integer','number')),
                  f'{path}: expected {kind}')
        if isinstance(schema.get('enum'), list):
            check(obj in schema['enum'], f'{path}: value outside enum')
        if isinstance(obj,dict):
            for field in ('required','required_fields'):
                keys = schema.get(field)
                if isinstance(keys,list) and all(text(x) for x in keys):
                    check(set(keys)<=set(obj), f'{path}: missing {sorted(set(keys)-set(obj))}')
            props = schema.get('properties',{})
            if isinstance(props,dict):
                for k in props.keys() & obj.keys():
                    walk(props[k],obj[k],path+'.'+k)
        if isinstance(obj,list):
            for i, entry in enumerate(obj):
                walk(schema.get('items'),entry,f'{path}[{i}]')
    walk(contract,result,'$')
    print('Read back case_id and explicit JSON schema rules. Inspect prose, evidence and files separately.')


if __name__ == '__main__':
    if len(sys.argv)!=3:
        sys.exit('Usage: python kit.py case.json result.json')
    validate(read(Path(sys.argv[1])),read(Path(sys.argv[2])))
