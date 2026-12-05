"""Objectives and endpoints from the transcribed objectives/endpoints table (TEST).
Moved out of produce.py unchanged so the breadth run uses the same rules; see produce.py for the conventions."""


import re


def map_objectives(q, text_of, local, code, record, pnum, design, table_graphs, SECTION_ROLES, TABLE_COLUMNS, OE_LEVELS):
    # objectives and endpoints from the transcribed table under the numbered 'Objectives and Endpoints' section
    def level_of(text):
        hits = [r for r in OE_LEVELS if r['printed_word'].lower() in text.lower()]
        return hits[0] if hits else None


    objectives = []
    roles_ci = {k.lower(): v for k, v in SECTION_ROLES.items()}
    oe_secs = [r.s for r in q('SELECT ?s ?t WHERE { GRAPH ?g { ?s a ct:Section ; dct:title ?t ; dct:identifier ?n } }')
               if roles_ci.get(str(r.t).strip().lower()) == 'objectives_endpoints']
    oe_boxes = [r.b for s in oe_secs for r in q(f"""SELECT ?b WHERE {{ GRAPH ?g {{ ?b a ct:TableBox ; dct:isPartOf <{s}> .
                ?row a ct:TableRow ; dct:isPartOf ?b }} }}""")]
    oe_boxes = sorted(set(oe_boxes), key=str)
    if not table_graphs or not oe_boxes:
        record(None, 'Objective / Endpoint', '-', 'required_source_untranscribed',
               'objectives and endpoints table not transcribed', [])
    LEVEL_TOKENS = {'primary', 'secondary', 'tertiary', 'exploratory', 'objective', 'objectives', 'endpoint',
                    'endpoints', 'other', 'and'}

    def is_level_phrase(t):
        toks = [x for x in re.split(r'[\s/,]+', t.strip().lower()) if x]
        return bool(toks) and all(x in LEVEL_TOKENS for x in toks) and level_of(t) is not None

    COLS = {k.lower(): v for k, v in TABLE_COLUMNS.items()}
    for box in oe_boxes:
        rows = sorted(q(f"""SELECT ?row ?pos WHERE {{ GRAPH ?g {{ ?row a ct:TableRow ; dct:isPartOf <{box}> ;
                       ct:position ?pos }} }}"""), key=lambda x: int(x.pos))

        def cells_of(row):
            return [(x.c, str(x.col), str(x.t)) for x in q(f"""SELECT ?c ?col ?t WHERE {{ GRAPH ?g {{ ?c dct:isPartOf <{row}> ;
                    ct:inColumn ?col }} OPTIONAL {{ GRAPH ?tg {{ ?c ct:text ?t }} }} }}""") if x.t is not None]
        # header row: the first row whose text names the objective and endpoint columns (reading, rule table)
        roles, start_at = {}, None
        for k, r in enumerate(rows):
            found = {col: COLS[t.strip().lower()] for c, col, t in cells_of(r.row) if t.strip().lower() in COLS}
            if set(found.values()) == {'objective', 'endpoint'}:
                roles, start_at = found, k + 1
                break
        if not roles:
            record(None, 'Objective / Endpoint', '-', 'not_carried', 'no table row names objective and endpoint columns',
                   [box])
            continue
        band, band_text = None, ''
        for r in rows[start_at:]:
            cl = cells_of(r.row)
            if cl and all(is_level_phrase(t) for _, _, t in cl):
                # band: every non-empty cell is a level phrase (one cell, or one per column; bold or not)
                band, band_text = r.row, ' / '.join(sorted({t.strip() for _, _, t in cl}))
                continue
            cells = {roles[col]: c for c, col, t in cl if col in roles}
            if 'objective' not in cells:
                continue
            otext_raw = text_of(cells['objective'])
            lead = re.match(r'^(Primary|Secondary|Tertiary|Exploratory)\b[:]?\s+', otext_raw)
            if lead:
                lev, lev_basis, lev_src = level_of(lead.group(1)), f'level word {lead.group(1)!r} first in the objective cell', cells['objective']
            elif band is not None:
                lev, lev_basis, lev_src = level_of(band_text), f'band {band_text!r} above the row', band
            else:
                lev = None
            if lev is None:
                record(None, 'Objective', 'level', 'not_carried', 'no level printed for the row (no band, no level word)', [r.row])
                continue
            oid = f'Objective_{local(r.row)}'
            n = len(objectives) + 1
            oitems = sorted(q(f"""SELECT ?i ?pos WHERE {{ GRAPH ?g {{ ?i a ct:ListItem ; dct:isPartOf+ <{cells['objective']}> ;
                            ct:position ?pos }} }}"""), key=lambda x: int(x.pos))
            otext = '\n'.join(text_of(x.i) for x in oitems) if oitems else otext_raw
            if lead and not oitems:
                otext = otext_raw[lead.end():]
            obj = {'id': oid, 'name': f'{pnum} objective {n}', 'text': otext,
                   'level': code(lev['objective_code'], lev['objective_decode'], 'C188725'), 'instanceType': 'Objective'}
            record(oid, 'Objective', 'text', 'mapped', 'objective cell of a table row (one objective per row; bullet items '
                   'joined, markers not carried)', [cells['objective']] + [x.i for x in oitems])
            record(oid, 'Objective', 'level', 'derived', f'{lev_basis} (rule table)', [lev_src])
            endpoints = []
            if 'endpoint' in cells:
                ec = cells['endpoint']
                lead_t = q(f"SELECT ?l WHERE {{ GRAPH ?tg {{ <{ec}> ct:leadText ?l }} }}")
                lead_t = str(lead_t[0].l) if lead_t else ''
                direct = q(f"SELECT ?i ?pos WHERE {{ GRAPH ?g {{ ?i a ct:ListItem ; dct:isPartOf <{ec}> ; ct:position ?pos }} }}")
                grouped = q(f"""SELECT ?i ?pos ?grp WHERE {{ GRAPH ?g {{ ?i a ct:ListItem ; dct:isPartOf ?p ; ct:position ?pos .
                            ?p a ct:CellGroup ; dct:isPartOf <{ec}> ; ct:label ?grp }} }}""")
                items = [(x.i, None, int(x.pos)) for x in direct] + [(x.i, str(x.grp), int(x.pos)) for x in grouped]
                items_list = items if items else [(ec, None, 0)]
                for node, grp, pos in sorted(items_list, key=lambda x: x[2]):
                    elev = level_of(grp) if grp else None
                    basis = f'cell group label {grp!r}' if elev else lev_basis
                    elev = elev or lev
                    eid = f'Endpoint_{local(node)}'
                    etext = text_of(node)
                    rule = 'endpoint cell (one endpoint)' if node == ec else 'bullet item of the endpoint cell (one endpoint per item)'
                    if lead_t and node != ec:
                        etext = f'{lead_t} {etext}'
                        rule += '; the cell lead is prefixed to each item (reading)'
                    endpoints.append({'id': eid, 'name': f'{pnum} endpoint {n}.{len(endpoints) + 1}', 'text': etext,
                                      'level': code(elev['endpoint_code'], elev['endpoint_decode'], 'C188726'),
                                      'instanceType': 'Endpoint'})
                    record(eid, 'Endpoint', 'text', 'mapped', rule, [node])
                    record(eid, 'Endpoint', 'level', 'derived', f'{basis} (rule table)', [node, lev_src])
                    record(eid, 'Endpoint', 'purpose', 'required_not_in_transcript', 'endpoint purpose not printed')
            if endpoints:
                obj['endpoints'] = endpoints
            objectives.append(obj)
    if objectives:
        design['objectives'] = objectives

    return objectives
