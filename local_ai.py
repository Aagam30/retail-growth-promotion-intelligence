"""Local language-model question answering over the Power BI promotion exports."""

import csv
import json
import os
from pathlib import Path
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import URLError


ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data' / 'processed'
URL = 'http://127.0.0.1:8766'
PORT = 8765
MODEL = 'Qwen2.5-1.5B-Instruct'
METRICS = {
    'all': 'Promotions analyzed',
    'display_gain': 'Display-week category gains',
    'offset': 'Display-week gains fully offset',
    'net_gain': 'Positive net category lift',
    'net_loss': 'Negative net category lift',
    'after_loss': 'Negative post-display category lift',
    'positive': 'Positive across controls',
    'negative': 'Negative across controls',
    'sensitive': 'Sensitive to controls',
    'substitution': 'Featured SKU gain with other product decline',
    'net': 'Net category lift',
    'display': 'Display-week category lift',
    'after': 'Next two weeks category lift',
    'featured': 'Display-week featured SKU lift',
    'other': 'Display-week other product lift',
}
LIFT_FIELDS = {
    'net': 'net_category_lift_usd', 'display': 'during_category_lift_usd',
    'after': 'after_category_lift_usd', 'featured': 'during_sku_lift_usd',
    'other': 'during_other_lift_usd',
}
SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'properties': {
        'action': {'enum': ['summary', 'count', 'breakdown', 'rank', 'detail', 'weekly', 'list', 'unclear']},
        'metric': {'enum': list(METRICS)},
        'category': {'enum': ['all', 'CHEESE', 'SOFT DRINKS']},
        'event': {'type': 'string'},
        'store': {'type': 'string'},
        'sku': {'type': 'string'},
        'week': {'type': 'string'},
        'direction': {'enum': ['highest', 'lowest']},
        'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20},
    },
}
SCHEMA['required'] = list(SCHEMA['properties'])

PROMPT = '''You are a retail promotion analytics query planner. Convert the question into one JSON object. Python will calculate the answer from CSVs. Do not calculate or invent data.
Actions: summary (overview), count (how many), breakdown (counts by category), rank (top/bottom events by dollar metric), detail (inspect one event), weekly (actual compared with expected for 5 weeks of one event), list (find matching events), unclear (unsupported).
Metrics: all (all events), display_gain (category lift > 0 during display week), offset (display gain fully offset over following 2 weeks), net_gain/net_loss (net category lift above/below zero), after_loss (category lift below zero in following 2 weeks), positive/negative/sensitive (assessment of stability across control stores), substitution (featured SKU gain with decline in other category products), net (display + next two weeks lift), display (display week lift), after (next 2 weeks lift), featured (featured SKU lift during display), other (other products lift during display).
Category must be all, CHEESE, or SOFT DRINKS. Default to all unless a category is mentioned. Event ID format store:SKU:week. For event/store/sku/week fields use exact digits or empty string. Direction highest or lowest; default highest. Limit default 5, use requested number. Carry filters from previous question only for follow-ups. When asked how many by category, use breakdown. When asked how many overall, use count. Use summary for comparison of categories unless asked for a count; use detail or weekly if a specific event is requested. Use rank for best/worst promotions. For weekly detail without an event, use the previous event or let Python ask for it. For counts use a count metric (e.g. display_gain, offset, positive) instead of dollar metric. Profit, margin, forecasts, and full-company revenue are unavailable; use unclear. Output only JSON.
Examples:
How many promotions were analyzed by category? -> {"action":"breakdown","metric":"all","category":"all","event":"","store":"","sku":"","week":"","direction":"highest","limit":5}
Which cheese promos had gains fully offset? -> {"action":"list","metric":"offset","category":"CHEESE","event":"","store":"","sku":"","week":"","direction":"highest","limit":20}
Top 3 soft drinks promotions by net lift -> {"action":"rank","metric":"net","category":"SOFT DRINKS","event":"","store":"","sku":"","week":"","direction":"highest","limit":3}
Show weekly sales for 429:1034686:34 -> {"action":"weekly","metric":"all","category":"all","event":"429:1034686:34","store":"","sku":"","week":"","direction":"highest","limit":5}
Cheese mein kitne promotions analyze hue? -> {"action":"count","metric":"all","category":"CHEESE","event":"","store":"","sku":"","week":"","direction":"highest","limit":5}
Kitne display-week gains poori tarah offset hue? -> {"action":"count","metric":"offset","category":"all","event":"","store":"","sku":"","week":"","direction":"highest","limit":5}
How many featured SKU gains came with declines in other products? -> {"action":"count","metric":"substitution","category":"all","event":"","store":"","sku":"","week":"","direction":"highest","limit":5}
'''


def load_rows(name):
    with (DATA / name).open(encoding='utf-8-sig', newline='') as source:
        return list(csv.DictReader(source))


def model_request(question, previous):
    context = f'Previous question and plan: {json.dumps(previous, ensure_ascii=False)}\n' if previous else ''
    headers = {'Content-Type': 'application/json'}
    token = os.environ.get('PROMOTION_AI_TOKEN')
    if token:
        headers['Authorization'] = f'Bearer {token}'
    request = Request(URL + '/v1/chat/completions', data=json.dumps({
        'messages': [{'role': 'system', 'content': PROMPT},
                     {'role': 'user', 'content': context + 'Question: ' + question}],
        'response_format': {'type': 'json_object', 'schema': SCHEMA},
        'temperature': 0, 'max_tokens': 350,
    }).encode(), headers=headers)
    with urlopen(request, timeout=180) as response:
        plan = json.loads(json.load(response)['choices'][0]['message']['content'])
    for key, spec in SCHEMA['properties'].items():
        value = plan.get(key)
        if 'enum' in spec and value not in spec['enum']:
            raise ValueError('The model could not interpret this question. Please rephrase.')
        if spec.get('type') == 'string' and not isinstance(value, str):
            raise ValueError('The model returned an invalid filter. Please rephrase.')
    if not isinstance(plan.get('limit'), int) or not 1 <= plan['limit'] <= 20:
        raise ValueError('The model returned an invalid result limit. Please rephrase.')
    # Resolve explicit filters and count/group wording against the model's query plan.
    # This prevents a generated plan from adding a category or identifier the user did not ask for.
    previous_plan = previous.get('plan', {}) if isinstance(previous, dict) else {}
    if not isinstance(previous_plan, dict):
        previous_plan = {}
    categories = []
    for category, pattern in [('CHEESE', r'\bcheese\b'), ('SOFT DRINKS', r'\b(?:soft[ -]?drinks?|sodas?)\b')]:
        if re.search(pattern, question, re.IGNORECASE):
            categories.append(category)
    if categories:
        plan['category'] = categories[0] if len(categories) == 1 else 'all'
    elif plan['category'] != previous_plan.get('category'):
        plan['category'] = 'all'
    event = re.search(r'\b\d+:\d+:\d+\b', question)
    if event:
        plan['event'] = event.group()
    for key in ('event', 'store', 'sku', 'week'):
        if plan[key] and plan[key] not in question and plan[key] != previous_plan.get(key):
            plan[key] = ''
    if (plan['action'] in ('count', 'breakdown', 'summary', 'list')
            and re.search(r'\b(?:featured|sku)\b', question, re.IGNORECASE)
            and re.search(r'\b(?:other products?|other items?|rest of (?:the )?category)\b', question, re.IGNORECASE)
            and re.search(r'\b(?:gains?|increases?|growth)\b', question, re.IGNORECASE)
            and re.search(r'\b(?:declines?|losses?|decreases?|drops?)\b', question, re.IGNORECASE)):
        plan['metric'] = 'substitution'
    if plan['action'] in ('count', 'breakdown', 'summary', 'list') and plan['metric'] not in LIFT_FIELDS:
        if re.search(r'\b(?:by|per|each)\s+(?:product\s+)?categor(?:y|ies)\b', question, re.IGNORECASE):
            plan['action'] = 'breakdown'
        elif re.search(r'\b(?:how many|number of|kitne|kitni|kitna)\b', question, re.IGNORECASE):
            plan['action'] = 'count'
        # A plain population-count request carries no lift or stability condition.
        if (re.search(r'\b(?:promotions?\s+(?:were\s+)?analy[sz]e(?:d)?|analy[sz]ed\s+promotions?)\b', question, re.IGNORECASE)
                and not re.search(r'\b(?:gain|gains|loss|losses|lift|offset|positive|negative|sensitive|decline|declines|substitution|control|controls)\b', question, re.IGNORECASE)):
            plan['metric'] = 'all'
    return plan


def number(row, field):
    return float(row[field])


def money(value, signed=False):
    sign = ('+' if signed and value > 0 else '') if value >= 0 else '−'
    return f'{sign}${abs(value):,.2f}'


def matches(row, metric):
    if metric == 'display_gain':
        return number(row, 'during_category_lift_usd') > 0
    if metric == 'offset':
        return matches(row, 'display_gain') and number(row, 'net_category_lift_usd') <= 0
    if metric == 'net_gain':
        return number(row, 'net_category_lift_usd') > 0
    if metric == 'net_loss':
        return number(row, 'net_category_lift_usd') < 0
    if metric == 'after_loss':
        return number(row, 'after_category_lift_usd') < 0
    if metric == 'substitution':
        return number(row, 'during_sku_lift_usd') > 0 and number(row, 'during_other_lift_usd') < 0
    if metric in ('positive', 'negative', 'sensitive'):
        return row['net_lift_assessment'].lower().startswith(metric)
    return True


def scope_rows(events, plan):
    filters = {'event_id': plan['event'], 'store_id': plan['store'],
               'product_id': plan['sku'], 'event_week': plan['week']}
    if plan['category'] != 'all':
        filters['product_category'] = plan['category']
    return [row for row in events if all(not value or row[key] == value for key, value in filters.items())]


def event_table(rows):
    return {
        'columns': ['Promotion ID', 'Category', 'Display lift', 'After lift', 'Net lift', 'Assessment'],
        'rows': [[row['event_id'], row['product_category'],
                  *[money(number(row, LIFT_FIELDS[key]), signed=True) for key in ('display', 'after', 'net')],
                  row['net_lift_assessment']] for row in rows],
    }


def counts(rows, metric):
    return sum(matches(row, metric) for row in rows)


def analyze(plan, events, weekly):
    action, metric = plan['action'], plan['metric']
    scope = scope_rows(events, plan)
    if action == 'unclear':
        return {'answer': 'I can analyze promotion counts, category lift, rankings, control stability and weekly actual vs expected sales. Try a question about these metrics.'}
    if not scope:
        return {'answer': 'No promotions match those filters. Check the category, store, SKU or promotion ID.'}
    label = METRICS[metric]
    selected = [row for row in scope if matches(row, metric)]
    result = {'scope': f'{len(scope)} promotion(s) in scope', 'source': 'promotion_events.csv'}
    if action == 'count':
        if metric in LIFT_FIELDS:
            return {'answer': 'Please specify a count condition, such as display-week gains, fully offset gains or positive across controls.'}
        result['answer'] = (f'{len(selected)} promotions analyzed.' if metric == 'all'
                            else f'{label}: {len(selected)} of {len(scope)} promotions.')
        if metric == 'offset':
            result['answer'] += f' {len(selected)} of the {counts(scope, "display_gain")} display-week gains were fully offset.'
        result['table'] = event_table(selected)
    elif action in ('summary', 'breakdown'):
        groups = {category: [row for row in scope if row['product_category'] == category]
                  for category in sorted({row['product_category'] for row in scope})}
        metrics = ['all', 'display_gain', 'offset', 'positive', 'negative', 'sensitive', 'substitution'] if action == 'summary' else [metric]
        if any(key in LIFT_FIELDS for key in metrics):
            return {'answer': 'Dollar lift is reported for individual promotions because event windows may overlap. Try ranking promotions by lift or inspecting one promotion.'}
        result['answer'] = (f'{len(scope)} promotions analyzed. {counts(scope, "display_gain")} delivered a display-week category gain, '
                            f'and {counts(scope, "offset")} of those gains were fully offset over the next two weeks.' if action == 'summary'
                            else f'{label}: ' + ', '.join(f'{category.title()} {counts(rows, metric)}' for category, rows in groups.items()) + '.')
        result['table'] = {'columns': ['Category', *[METRICS[key] for key in metrics]],
                           'rows': [[category, *[counts(rows, key) for key in metrics]] for category, rows in groups.items()]}
    elif action in ('detail', 'weekly'):
        if len(scope) != 1:
            result['answer'] = 'Which promotion should I inspect? Choose one of these promotion IDs.'
            result['table'] = event_table(scope)
        else:
            row = scope[0]
            display, after, net = (number(row, LIFT_FIELDS[key]) for key in ('display', 'after', 'net'))
            result['answer'] = (f'Promotion {row["event_id"]} ({row["product_category"]}) recorded {money(display, True)} category lift during the display week, '
                                f'{money(after, True)} over the next two weeks, and {money(net, True)} net lift against expectations. '
                                f'Control assessment: {row["net_lift_assessment"]} ({row["control_count"]} comparison stores).')
            result['answer'] += (f' In the display week, actual category sales were {money(number(row, "during_actual_category_usd"))} '
                                 f'against {money(number(row, "during_expected_category_usd"))} expected; '
                                 f'featured SKU lift was {money(number(row, "during_sku_lift_usd"), True)} and other-products lift '
                                 f'was {money(number(row, "during_other_lift_usd"), True)}.')
            observations = sorted((item for item in weekly if item['event_id'] == row['event_id']), key=lambda item: int(item['week']))
            result['table'] = {'columns': ['Week', 'Phase', 'Actual sales', 'Expected sales', 'Category lift'],
                               'rows': [[item['week'], item['phase'], money(number(item, 'actual_category_usd')),
                                         money(number(item, 'expected_category_usd')), money(number(item, 'category_lift_usd'), True)]
                                        for item in observations]}
            result['source'] = 'promotion_events.csv + promotion_weekly.csv'
    elif action == 'rank':
        field = LIFT_FIELDS.get(metric, LIFT_FIELDS['net'])
        ranked = sorted(selected, key=lambda row: number(row, field), reverse=plan['direction'] == 'highest')[:plan['limit']]
        result['answer'] = f'{len(ranked)} promotion(s) ranked by {METRICS[metric if metric in LIFT_FIELDS else "net"].lower()}, {plan["direction"]} first.'
        result['table'] = event_table(ranked)
        if ranked and metric in ('featured', 'other'):
            result['table']['columns'].append(label)
            for cells, row in zip(result['table']['rows'], ranked):
                cells.append(money(number(row, field), True))
    else:
        result['answer'] = f'{len(selected)} of {len(scope)} promotions match {label.lower()}.'
        result['table'] = event_table(selected[:plan['limit']])
        if len(selected) > plan['limit']:
            result['answer'] += f' Showing the first {plan["limit"]} matching promotions.'
    result['note'] = 'Expected sales use matched-store estimates. Event windows can overlap; dollar lifts are compared per promotion.'
    return result


class Handler(BaseHTTPRequestHandler):
    def reply(self, value, status=200, content_type='application/json'):
        body = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', content_type + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/':
            self.reply((ROOT / 'local_ai.html').read_bytes(), content_type='text/html')
        elif self.path == '/status':
            try:
                with urlopen(URL + '/health', timeout=2) as response:
                    ready = response.status == 200
            except (URLError, TimeoutError):
                ready = False
            state = ROOT / 'data' / 'local_ai' / 'status.json'
            message = json.loads(state.read_text(encoding='utf-8')).get('message') if state.exists() else 'Local model starting…'
            self.reply({'ready': ready, 'model': MODEL, 'promotions': len(load_rows('promotion_events.csv')),
                        'weeks': len(load_rows('promotion_weekly.csv')), 'message': message})
        else:
            self.reply({'error': 'Page not found.'}, 404)

    def do_POST(self):
        if self.path != '/ask':
            self.reply({'error': 'Page not found.'}, 404)
            return
        try:
            if self.headers.get_content_type() != 'application/json':
                raise ValueError('Send the question as JSON.')
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 12000:
                raise ValueError('Question is missing or too long.')
            body = json.loads(self.rfile.read(length))
            question = body.get('question', '').strip()
            if not question or len(question) > 1000:
                raise ValueError('Enter a question of up to 1,000 characters.')
            plan = model_request(question, body.get('previous'))
            result = analyze(plan, load_rows('promotion_events.csv'), load_rows('promotion_weekly.csv'))
            result['plan'] = plan
            self.reply(result)
        except (URLError, TimeoutError):
            self.reply({'error': 'The local model is still starting or unavailable. Check the launcher and try again.'}, 503)
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            self.reply({'error': str(error)}, 400)


if __name__ == '__main__':
    print(f'Promotion AI is available at http://127.0.0.1:{PORT}/', flush=True)
    ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
