"""Generate the Power BI report, its semantic model, and Copilot metadata."""

from argparse import ArgumentParser
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / 'powerbi'
NAME = 'Retail Growth and Promotion Intelligence'
REPORT = OUTPUT / f'{NAME}.Report'
MODEL = OUTPUT / f'{NAME}.SemanticModel'
SCHEMA = 'https://developer.microsoft.com/json-schemas/fabric/'
DEFINITION = 'item/report/definition/'
COPILOT = 'item/semanticModel/copilot/'
MONEY = '"$"#,0.00;("$"#,0.00);"$"0.00'
SIGNED = '+"$"#,0.00;-"$"#,0.00;"$"0.00'
INK, MUTED, PAPER = '#15273B', '#465E74', '#F0F4F8'
BLUE, TEAL, RED, AMBER = '#1765C1', '#007C70', '#AF423C', '#80560B'
WHITE, EDGE = '#FFFFFF', '#D9E4EF'
SCORE, DETAIL = 'a28b5ef835f34946940a', 'b50bf6e677694c43a314'
ASK = '99bd5f791bb84882adb2'


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def schema(path):
    return {'$schema': f'{SCHEMA}{path}/schema.json'}


def lit(value):
    if isinstance(value, bool):
        value = str(value).lower()
    elif isinstance(value, (int, float)):
        value = f'{value}D'
    else:
        value = "'" + value.replace("'", "''") + "'"
    return {'expr': {'Literal': {'Value': value}}}


def color(value):
    return {'solid': {'color': lit(value)}}


def obj(**properties):
    return [{'properties': properties}]


def binding(table, name, measure=False):
    kind = 'Measure' if measure else 'Column'
    return {
        'field': {kind: {'Expression': {'SourceRef': {'Entity': table}}, 'Property': name}},
        'queryRef': f'{table}.{name}', 'nativeQueryRef': name,
    }


def visual(page, name, kind, box, groups=None, *, title=None, objects=None, order=None, background=WHITE):
    x, y, w, h = box
    containers = {
        'background': obj(show=lit(background is not None), color=color(background or WHITE), transparency=lit(0)),
        'title': obj(show=lit(bool(title)), text=lit(title or ''), fontColor=color(INK), fontSize=lit(13), bold=lit(True)),
        'border': obj(show=lit(background == WHITE), color=color(EDGE), radius=lit(8)),
    }
    definition = {'visualType': kind, 'visualContainerObjects': containers}
    if groups:
        query = {'queryState': {role: {'projections': fields} for role, fields in groups.items()}}
        if order:
            field, direction = order
            query['sortDefinition'] = {'sort': [{'field': field['field'], 'direction': direction}]}
        definition['query'] = query
    if objects:
        definition['objects'] = objects
    result = {
        **schema(DEFINITION + 'visualContainer/2.7.0'), 'name': name,
        'position': {'x': x, 'y': y, 'z': 0, 'width': w, 'height': h, 'tabOrder': y * 2000 + x},
        'visual': definition,
    }
    return result


def save_visual(page, definition):
    write(REPORT / 'definition/pages' / page / 'visuals' / definition['name'] / 'visual.json', definition)


def text(page, name, box, *lines, background=None):
    paragraphs = [{
        'textRuns': [{'value': value, 'textStyle': {'fontFamily': family, 'fontSize': f'{size}pt', 'color': fill}}],
    } for value, size, family, fill in lines]
    save_visual(page, visual(page, name, 'textbox', box, background=background,
                            objects={'general': obj(paragraphs=paragraphs)}))


def ai_button(page, name, box, label):
    def state(**properties):
        return {'properties': properties, 'selector': {'id': 'default'}}

    result = visual(page, name, 'actionButton', box, background=None, objects={
        'text': [*obj(show=lit(True)), state(text=lit(label), fontSize=lit(14),
                 fontColor=color(WHITE), horizontalAlignment=lit('center'))],
        'icon': obj(show=lit(False)),
        'fill': [*obj(show=lit(True)), state(fillColor=color(BLUE))],
        'outline': obj(show=lit(False)),
        'shape': [*obj(tileShape=lit('rectangleRounded'), roundEdge=lit(8)),
                  state(tileShape=lit('rectangleRounded'))],
    })
    result['visual']['visualContainerObjects']['visualLink'] = obj(
        show=lit(True), type=lit('WebUrl'), webUrl=lit('http://127.0.0.1:8765/'),
        tooltip=lit('Open the local Promotion AI chatbot'))
    result['howCreated'] = 'InsertVisualButton'
    save_visual(page, result)


def slicer(page, name, box, field, label, default=None):
    projection = binding('Promotions', field)
    projection['active'] = True
    result = visual(page, name, 'slicer', box, {'Values': [projection]}, title=label,
                    objects={'data': obj(mode=lit('Dropdown')),
                             'selection': obj(singleSelect=lit(default is not None)), 'header': obj(show=lit(False))})
    if default:
        series = {'Column': {'Expression': {'SourceRef': {'Source': 'p'}}, 'Property': field}}
        result['visual']['objects']['general'] = obj(filter={'filter': {
            'Version': 2, 'From': [{'Name': 'p', 'Entity': 'Promotions', 'Type': 0}],
            'Where': [{'Condition': {'In': {'Expressions': [series], 'Values': [[lit(default)['expr']]]}}}],
        }})
    save_visual(page, result)


def card(page, name, box, label, measure, accent, font_size=30):
    save_visual(page, visual(page, name, 'card', box, {'Values': [binding('Promotions', measure, True)]},
                            title=label, objects={
                                'labels': obj(color=color(accent), fontSize=lit(font_size)),
                                'categoryLabels': obj(show=lit(False)),
                            }))


def table(page, name, box, label, fields, order=None):
    save_visual(page, visual(page, name, 'tableEx', box, {'Values': fields}, title=label, order=order, objects={
        'total': obj(totals=lit(False)),
        'grid': obj(gridHorizontal=lit(True), gridHorizontalColor=color(EDGE), rowPadding=lit(3)),
        'columnHeaders': obj(fontColor=color(WHITE), backColor=color(INK), bold=lit(True), fontSize=lit(10)),
        'values': obj(fontColor=color(INK), backColorSecondary=color('#F2F7FC'), fontSize=lit(10)),
    }))


def chart(page, name, kind, box, title, axis, measures):
    axis_field = binding('Weekly Sales', axis)
    axis_field['active'] = True
    series = [binding('Weekly Sales', measure, True) for measure in measures]
    objects = {
        'legend': obj(show=lit(True), position=lit('Top'), showTitle=lit(False)),
        'categoryAxis': obj(showAxisTitle=lit(False)),
        'valueAxis': obj(showAxisTitle=lit(False)),
        'dataPoint': [{'properties': {'fill': color(tone)}, 'selector': {'metadata': field['queryRef']}}
                      for tone, field in zip((BLUE, TEAL), series, strict=True)],
    }
    if kind == 'lineChart':
        objects['lineStyles'] = obj(showMarker=lit(True), markerSize=lit(5), strokeWidth=lit(3))
        objects['lineStyles'].append({'properties': {'lineStyle': lit('dashed')},
                                      'selector': {'metadata': series[1]['queryRef']}})
    save_visual(page, visual(page, name, kind, box, title=title,
                            groups={'Category': [axis_field], 'Y': series},
                            objects=objects, order=(axis_field, 'Ascending')))


def column(name, source, data_type, fmt=None, **options):
    definition = {'name': name, 'sourceColumn': source, 'dataType': data_type, 'summarizeBy': 'none', **options}
    if fmt:
        definition['formatString'] = fmt
    return definition


def measure(name, expression, fmt, description):
    return {'name': name, 'expression': expression, 'formatString': fmt, 'description': description}


def imported_table(name, filename, columns, measures, *, phase=False):
    m_type = {'string': 'type text', 'int64': 'Int64.Type', 'double': 'type number', 'boolean': 'type logical'}
    types = ', '.join(f'{{"{c["sourceColumn"]}", {m_type[c["dataType"]]}}}'
                      for c in columns if c['sourceColumn'] != 'phase_order')
    source = [
        'let',
        f'    Source = Csv.Document(File.Contents(CsvFolder & "\\{filename}"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
        '    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),',
        f'    Typed = Table.TransformColumnTypes(Headers, {{{types}}}, "en-US")' + (',' if phase else ''),
    ]
    if phase:
        source += ['    SortedPhase = Table.AddColumn(Typed, "phase_order", each if [phase] = "Before" then 1 else if [phase] = "During" then 2 else 3, Int64.Type)']
    source += ['in', '    SortedPhase' if phase else '    Typed']
    return {'name': name, 'columns': columns, 'measures': measures,
            'partitions': [{'name': name, 'mode': 'import', 'source': {'type': 'm', 'expression': source}}]}


def write_model(csv_folder):
    p_columns = [column('Promotion', 'event_id', 'string'), column('Store', 'store_id', 'string'),
                 column('Featured SKU', 'product_id', 'string'), column('Category', 'product_category', 'string'),
                 column('Display Week', 'event_week', 'int64', '0'), column('Controls', 'control_count', 'int64', '0'),
                 column('Assessment', 'net_lift_assessment', 'string'),
                 column('Overlapping Event', 'overlaps_another_event', 'boolean')]
    event_metrics = [
        ('Featured SKU Lift', 'during_sku_lift_usd', 'Actual minus expected sales of the featured SKU in the display week.'),
        ('Other Products Lift', 'during_other_lift_usd', 'Actual minus expected sales of the remaining category products in the display week.'),
        ('Display Week Lift', 'during_category_lift_usd', 'Actual minus expected total category sales in the display week.'),
        ('After Lift', 'after_category_lift_usd', 'Actual minus expected total category sales across both weeks after the display.'),
        ('Net Category Lift', 'net_category_lift_usd', 'Total category lift across the display week and both following weeks, in USD.'),
        ('Lowest Control Check', 'min_net_lift_usd', 'Lowest net category lift after excluding one comparison store at a time.'),
        ('Highest Control Check', 'max_net_lift_usd', 'Highest net category lift after excluding one comparison store at a time.'),
    ]
    p_measures = [measure('Promotions Analyzed', 'COALESCE(COUNTROWS(Promotions), 0)', '0',
                          'Number of screened display events in the current filters.')]
    for name, status in [('Positive Events', 'Positive across controls'), ('Negative Events', 'Negative across controls'),
                         ('Sensitive Events', 'Sensitive to controls')]:
        p_measures.append(measure(name, f'COALESCE(CALCULATE(COUNTROWS(Promotions), KEEPFILTERS(Promotions[Assessment] = "{status}")), 0)', '0',
                                  f'Count of promotion events classified as "{status}" by the leave-one-store-out checks.'))
    for name, key, description in event_metrics:
        p_columns.append(column(key, key, 'double', SIGNED, isHidden=True))
        p_measures.append(measure(name, f'IF(HASONEVALUE(Promotions[Promotion]), SELECTEDVALUE(Promotions[{key}]))',
                                  SIGNED, f'{description} Returns a value only for a single promotion.'))
    for name, description, filters in [
        ('Events with Display Week Gain', 'Count of events with positive category lift in the display week.',
         ['Promotions[during_category_lift_usd] > 0']),
        ('Display Gains Fully Offset', 'Count of positive display-week category gains fully offset within the following two weeks.',
         ['Promotions[during_category_lift_usd] > 0', 'Promotions[net_category_lift_usd] <= 0']),
        ('SKU Gains with Other Products Down', 'Count of events with positive featured SKU lift and negative rest-of-category lift in the display week.',
         ['Promotions[during_sku_lift_usd] > 0', 'Promotions[during_other_lift_usd] < 0']),
    ]:
        conditions = ', '.join(f'KEEPFILTERS({condition})' for condition in filters)
        p_measures.append(measure(name, f'COALESCE(CALCULATE(COUNTROWS(Promotions), {conditions}), 0)', '0', description))
    w_columns = [column('Promotion Key', 'event_id', 'string', isHidden=True), column('Week', 'week', 'int64', '0'),
                 column('Phase', 'phase', 'string', sortByColumn='Phase Order'),
                 column('Phase Order', 'phase_order', 'int64', '0', isHidden=True)]
    w_measures = []
    for name, key, fmt, description in [
        ('Actual', 'actual_category_usd', MONEY, 'Recorded category sales in the selected weeks.'),
        ('Expected', 'expected_category_usd', MONEY, 'Estimated category sales based on comparable stores, scaled to the treated store’s pre-event sales.'),
        ('Weekly SKU Lift', 'sku_lift_usd', SIGNED, 'Actual minus expected featured SKU sales in the selected weeks.'),
        ('Weekly Other Lift', 'other_lift_usd', SIGNED, 'Actual minus expected sales of other category products in the selected weeks.'),
        ('Weekly Category Lift', 'category_lift_usd', SIGNED, 'Actual minus expected total category sales in the selected weeks.'),
    ]:
        w_columns.append(column(key, key, 'double', fmt, isHidden=True))
        w_measures.append(measure(name, f"IF(HASONEVALUE(Promotions[Promotion]), SUM('Weekly Sales'[{key}]))", fmt,
                                  f'{description} Returns a value only for a single promotion.'))
    w_measures += [measure(f'{name} per Week', f"DIVIDE([{name}], DISTINCTCOUNT('Weekly Sales'[Week]))", MONEY,
                           f'{name} category sales divided by the number of observed weeks for one promotion.')
                   for name in ('Actual', 'Expected')]
    promotions = imported_table('Promotions', 'promotion_events.csv', p_columns, p_measures)
    promotions['description'] = 'One row per screened display event. Promotion identifies store, featured SKU and display week.'
    weekly = imported_table('Weekly Sales', 'promotion_weekly.csv', w_columns, w_measures, phase=True)
    weekly['description'] = 'One row per observed promotion-week, including two baseline weeks, the display week and two following weeks.'
    folder = csv_folder.replace('"', '""')
    model = {
        'name': NAME, 'compatibilityLevel': 1604,
        'model': {
            'culture': 'en-US', 'sourceQueryCulture': 'en-US', 'defaultPowerBIDataSourceVersion': 'powerBI_V3',
            'expressions': [{'name': 'CsvFolder', 'kind': 'm', 'expression':
                             f'"{folder}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]'}],
            'tables': [promotions, weekly],
            'relationships': [{'name': '2abe5956-361c-47a4-98e6-f5d55e86aca9', 'fromTable': 'Weekly Sales',
                               'fromColumn': 'Promotion Key', 'toTable': 'Promotions', 'toColumn': 'Promotion',
                               'fromCardinality': 'many', 'toCardinality': 'one', 'crossFilteringBehavior': 'oneDirection'}],
        },
    }
    write(MODEL / 'definition.pbism', {**schema('item/semanticModel/definitionProperties/1.0.0'), 'version': '1.0',
                                        'settings': {'qnaEnabled': True}})
    write(MODEL / 'model.bim', model)
    write_copilot(model['model']['tables'])


def write_copilot(tables):
    synonyms = {
        'Promotion': ['promotion ID', 'event ID', 'promo'],
        'Featured SKU': ['promoted item', 'featured product'],
        'Display Week': ['promo week', 'event week'],
        'After Lift': ['post-promotion lift', 'post-promo dip'],
        'Net Category Lift': ['net lift', 'three-week category lift'],
        'Positive Events': ['robustly positive promotions'],
        'Display Gains Fully Offset': ['fully offset display gains'],
        'SKU Gains with Other Products Down': ['possible product substitution events'],
        'Actual': ['actual category sales', 'observed category sales'],
        'Expected': ['expected category sales', 'matched-store baseline'],
        'Phase': ['promotion phase'],
    }
    copilot_tables = []
    for table in tables:
        copilot_table = {'name': table['name'], 'visibility': 'Visible'}
        for group in ('columns', 'measures'):
            copilot_table[group] = [
                {'name': item['name'], 'visibility': 'Hidden' if item.get('isHidden') else 'Visible',
                 **({'synonyms': synonyms[item['name']]} if item['name'] in synonyms else {})}
                for item in table[group]
            ]
        copilot_tables.append(copilot_table)

    path = MODEL / 'Copilot'
    version = {**schema('item/version/1.0.0'), 'version': '1.0.0'}
    write(path / 'version.json', version)
    write(path / 'Instructions' / 'version.json', version)
    write(path / 'schema.json', {**schema(COPILOT + 'schema/1.0.0'), 'tables': copilot_tables})
    write(path / 'settings.json', {**schema(COPILOT + 'settings/1.0.0'), 'indexingEnabled': True})
    write(path / 'examplePrompts.json', {**schema(COPILOT + 'examplePrompts/1.0.0'), 'prompts': [
        'How many promotions were analyzed by category?',
        'How many display-week gains were fully offset in the next two weeks?',
        'For promotion 429:1034686:34, did the display-week category gain hold after the promotion?',
        'Show actual versus expected category sales by week and phase for promotion 429:1034686:34.',
        'How many events had a featured SKU gain while other products in its category declined?',
    ]})
    (path / 'Instructions' / 'instructions.md').write_text("""# Retail promotion analysis

- A promotion is a featured SKU display at one store in one week. Its ID uses store:SKU:week. Use the Promotion field to identify one event. If a request needs one event and the ID is missing or ambiguous, ask for it.
- Expected sales are estimates from comparable stores, scaled to pre-display sales. Lift is actual minus expected, in USD. Before covers two observed baseline weeks, which may be nonconsecutive. During is the display week. After covers the next two weeks together. Use Actual per Week and Expected per Week to compare phases of different lengths.
- For one event, use Display Week Lift, After Lift, and Net Category Lift to answer whether an initial category gain held. Use Featured SKU Lift and Other Products Lift together for possible product substitution. Positive Featured SKU Lift plus negative Other Products Lift is consistent with substitution. A positive display-week category lift plus a negative After Lift is consistent with sales shifting across weeks. Treat both patterns as estimates and mention that other products can have concurrent displays.
- Use Display Gains Fully Offset to count events whose display-week category gain was positive and whose Net Category Lift was zero or negative. Use Events with Display Week Gain for the denominator if asked what share were offset. Use SKU Gains with Other Products Down for the count of possible product substitution events.
- For rankings or comparisons across promotions, group by Promotion and include Category. Event windows can overlap, so report dollar lifts per event and use counts for portfolio summaries. Positive Events and Negative Events refer to results whose direction held when one comparison store was dropped. Sensitive Events refers to results whose direction depended on the chosen stores.
- Use the available measures and show the event or filters used. If asked about profit, ROI, spend, or causal impact, explain that the model provides estimated sales lift and lacks the inputs needed to answer those questions.
""", encoding='utf-8')


def write_report():
    write(OUTPUT / f'{NAME}.pbip', {**schema('pbip/pbipProperties/1.0.0'), 'version': '1.0',
                                   'artifacts': [{'report': {'path': REPORT.name}}]})
    write(REPORT / 'definition.pbir', {**schema('item/report/definitionProperties/2.0.0'), 'version': '4.0',
                                      'datasetReference': {'byPath': {'path': f'../{MODEL.name}'}}})
    write(REPORT / 'definition/version.json', {**schema(DEFINITION + 'versionMetadata/1.0.0'), 'version': '2.0.0'})
    write(REPORT / 'definition/report.json', {**schema(DEFINITION + 'report/3.3.0'), 'themeCollection': {'baseTheme': {
        'name': 'CY25SU12', 'reportVersionAtImport': {'visual': '2.5.0', 'report': '3.1.0', 'page': '2.3.0'},
        'type': 'SharedResources'}}, 'resourcePackages': [{'name': 'SharedResources', 'type': 'SharedResources',
                                                        'items': [{'name': 'CY25SU12', 'path': 'BaseThemes/CY25SU12.json', 'type': 'BaseTheme'}]}]})
    write(REPORT / 'definition/pages/pages.json', {**schema(DEFINITION + 'pagesMetadata/1.1.0'),
                                                  'pageOrder': [SCORE, DETAIL, ASK], 'activePageName': SCORE})
    for page, label in [(SCORE, 'Promotion Scorecard'), (DETAIL, 'Before, During & After'), (ASK, 'Ask Promotions')]:
        write(REPORT / 'definition/pages' / page / 'page.json', {**schema(DEFINITION + 'page/2.1.0'),
            'name': page, 'displayName': label, 'displayOption': 'FitToPage', 'height': 770, 'width': 1280,
            'objects': {'background': obj(color=color(PAPER), transparency=lit(0))}})

    for page, title, subtitle in [
        (SCORE, 'Promotion Scorecard', 'Retail Growth & Promotion Intelligence  |  Cheese and Soft Drinks'),
        (DETAIL, 'Before, During & After', 'Category sales against a matched-store baseline  |  USD'),
        (ASK, 'Ask Promotions', 'Explore promotion results using natural language'),
    ]:
        text(page, 'page_heading', (22, 15, 1236, 87), (title, 27, 'Segoe UI Semibold', WHITE),
             (subtitle, 12, 'Segoe UI', '#CFDFF0'), background=INK)

    slicer(SCORE, 'category_filter', (22, 115, 288, 72), 'Category', 'Category')
    slicer(SCORE, 'assessment_filter', (324, 115, 288, 72), 'Assessment', 'Control stability')
    card(SCORE, 'display_gains', (628, 115, 308, 72), 'Display-week gains', 'Events with Display Week Gain', TEAL, font_size=24)
    card(SCORE, 'offset_gains', (950, 115, 308, 72), 'Gains fully offset', 'Display Gains Fully Offset', RED, font_size=24)
    for index, (title, name, fill) in enumerate([
        ('Promotions analyzed', 'Promotions Analyzed', BLUE), ('Positive across controls', 'Positive Events', TEAL),
        ('Negative across controls', 'Negative Events', RED), ('Sensitive to controls', 'Sensitive Events', AMBER),
    ]):
        card(SCORE, f'score_card_{index}', (22 + 313 * index, 199, 297, 102), title, name, fill)
    net = binding('Promotions', 'Net Category Lift', True)
    fields = [binding('Promotions', name) for name in ('Category', 'Store', 'Featured SKU', 'Display Week', 'Controls')]
    fields += [binding('Promotions', name, True) for name in ('Featured SKU Lift', 'Other Products Lift', 'Display Week Lift', 'After Lift')]
    fields += [net, binding('Promotions', 'Assessment')]
    table(SCORE, 'event_scorecard', (22, 315, 1236, 350), 'Promotion lift by event · USD', fields, (net, 'Descending'))
    text(SCORE, 'copilot_prompt', (22, 675, 1236, 34),
         ('Ask questions in natural language using the free local AI chatbot on the Ask Promotions tab.', 11, 'Segoe UI', INK),
         background=WHITE)
    text(SCORE, 'scope_note', (23, 716, 1235, 50),
         ('Net lift covers the display week and two weeks after. Event windows can overlap, so lifts are reported per event.',
          11, 'Segoe UI', MUTED),
         ('Control stability shows whether the lift direction held when a comparison store was removed.', 10, 'Segoe UI', MUTED))

    slicer(DETAIL, 'promotion_filter', (22, 115, 297, 88), 'Promotion', 'Promotion · Store : SKU : Week', '429:1034686:34')
    for index, (title, name, fill) in enumerate([
        ('Display week lift', 'Display Week Lift', BLUE), ('Next two weeks lift', 'After Lift', AMBER),
        ('Net category lift', 'Net Category Lift', TEAL),
    ]):
        card(DETAIL, f'detail_card_{index}', (335 + 313 * index, 115, 297, 88), title, name, fill)
    chart(DETAIL, 'weekly_trend', 'lineChart', (22, 216, 735, 280), 'Weekly category sales · USD', 'Week', ('Actual', 'Expected'))
    chart(DETAIL, 'phase_comparison', 'clusteredColumnChart', (771, 216, 487, 280), 'Average weekly sales by phase · USD',
          'Phase', ('Actual per Week', 'Expected per Week'))
    week = binding('Weekly Sales', 'Week')
    table(DETAIL, 'weekly_breakdown', (22, 508, 1236, 199), 'Weekly breakdown · USD',
          [week, binding('Weekly Sales', 'Phase')] + [binding('Weekly Sales', name, True) for name in
           ('Actual', 'Expected', 'Weekly SKU Lift', 'Weekly Other Lift', 'Weekly Category Lift')], (week, 'Ascending'))
    text(DETAIL, 'method_note', (23, 716, 1235, 41),
         ('Before uses two observed baseline weeks. Expected sales are estimates, and other products may also have been on display.',
          11, 'Segoe UI', MUTED))

    text(ASK, 'ai_intro', (22, 117, 795, 198),
         ('Promotion AI', 25, 'Segoe UI Semibold', INK),
         ('Ask questions about sales growth, offset gains, category performance and individual promotions.', 15, 'Segoe UI', MUTED),
         ('The local Qwen language model interprets your question. Python calculates results directly from the same CSVs used in this report.',
          13, 'Segoe UI', MUTED), background=WHITE)
    ai_button(ASK, 'promotion_questions', (22, 333, 360, 56), 'Open local AI chatbot')
    text(ASK, 'question_examples', (835, 117, 423, 430),
         ('Try these questions', 18, 'Segoe UI Semibold', INK),
         ('How many promotions were analyzed by category?', 13, 'Segoe UI', INK),
         ('How many display-week gains were fully offset?', 13, 'Segoe UI', INK),
         ('Top 3 promotions by net category lift', 13, 'Segoe UI', INK),
         ('Show weekly actual vs expected sales for 429:1034686:34', 13, 'Segoe UI', INK),
         background=WHITE)
    text(ASK, 'copilot_help', (22, 407, 795, 238),
         ('How to connect', 18, 'Segoe UI Semibold', INK),
         ('1. Run Start Promotion AI.cmd in the project folder. The first launch downloads the free model.', 13, 'Segoe UI', MUTED),
         ('2. Wait for the model to show Ready, then Ctrl+click Open local AI chatbot in Power BI Desktop.', 13, 'Segoe UI', MUTED),
         ('3. The chatbot opens in your browser and answers from the project data.', 13, 'Segoe UI', MUTED),
         ('http://127.0.0.1:8765/', 12, 'Segoe UI', BLUE),
         background=WHITE)
    text(ASK, 'query_note', (22, 716, 1236, 41),
         ('Compare dollar lifts by individual promotion because event windows may overlap. Use counts for overall results.',
          11, 'Segoe UI', MUTED))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--csv-folder', default=str(ROOT / 'data' / 'processed'),
                        help='Absolute path to the directory containing the promotion CSVs.')
    parser.add_argument('--output-dir', type=Path, default=OUTPUT,
                        help='Folder for the generated Power BI project.')
    args = parser.parse_args()
    OUTPUT = args.output_dir.resolve()
    REPORT = OUTPUT / f'{NAME}.Report'
    MODEL = OUTPUT / f'{NAME}.SemanticModel'
    if (MODEL / 'definition').is_dir():
        parser.error('The destination contains a Desktop-saved TMDL model. Use --output-dir to generate a fresh project.')
    write_model(args.csv_folder)
    write_report()
    print(f'Open {OUTPUT / (NAME + ".pbip")}')
