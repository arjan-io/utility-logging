"""Water meter forms in the authenticated tariff service."""
from . import water_meter as meter
from .tariff_overview import document, esc, nav


def volume(value):
    return "—" if value is None else "{},{:03d} m³".format(*divmod(value, 1000))


def hidden(**fields):
    return "".join(f'<input type="hidden" name="{key}" value="{esc(value)}">' for key, value in fields.items())


def preview(connection, token, form):
    rows = meter.records(connection)
    row = meter.prepare(rows, form)
    expected = row["expected_liters"]
    anchor = meter.latest(rows)
    detail = ""
    if expected is not None:
        used = row["actual_liters"] - anchor["actual_liters"]
        if used:
            percent = 100 * (row["actual_liters"] - expected) / used
            detail = f" ({percent:+.2f}% van het werkelijke verbruik)".replace(".", ",")
    elif anchor:
        detail = "De pulsteller is vervangen of teruggelopen. Vanaf deze stand tellen we verder."
    fields = hidden(csrf=token, version=meter.version(rows), reading=form["reading"], note=row["note"],
                    sample=f'{row["counter_id"]}:{row["pulses_total"]}')
    return document("Controleer de waterstand", nav() + f"""
        <h1>Controleer de waterstand</h1><section>
        <p>Berekend · {volume(expected)}</p>
        <h2>Afgelezen · {volume(row["actual_liters"])}</h2>
        <p>{meter.difference(row) if expected is not None else ""}{detail}</p><p>{esc(row["note"])}</p>
        <p>Alleen de meterstand verandert. Verbruik en kosten blijven gelijk.</p>
        <form method="post" action="/watermeter/save">{fields}
        <button>Meterstand opslaan</button> <a href="/watermeter">Annuleren</a></form></section>""")


def page(connection, token, notice):
    rows = meter.records(connection, admin=True)
    anchor = meter.latest(rows)
    sample = meter.read_counter()
    expected = meter.estimate(anchor, sample)
    fields = hidden(csrf=token, version=meter.version(rows))
    form = "<p>Geen recente pulsteller. Controleer water en water-sync op de Pi.</p>"
    if sample:
        title = "Meterstand invoeren" if expected is None else "Meterstand controleren"
        form = f"""<h2>{title}</h2><p>Berekende stand · {volume(expected)}</p>
        <p>Lees de meter af terwijl er geen water loopt. Gebruik een komma voor de liters.</p>
        <form method="post" action="/watermeter/check">{fields}
        <div class="grid"><label>Afgelezen stand (m³)
        <input name="reading" inputmode="decimal" placeholder="1284,637" required></label>
        <label>Toelichting (optioneel)<input name="note" maxlength="255"></label></div>
        <button>Controleer stand</button></form>"""
    history = []
    for row in rows:
        status = "Ingetrokken" if row["withdrawn_at_utc"] else "Eerder"
        if row is anchor:
            status = f"""Actueel<details><summary>Intrekken</summary>
            <form method="post" action="/watermeter/withdraw">{fields}{hidden(id=row['id'])}
            <label><input type="checkbox" name="confirm" value="yes" required>
            Terug naar de vorige stand met pulsteller, indien beschikbaar</label>
            <button>Intrekken bevestigen</button></form></details>"""
        history.append(f"""<tr><td>{meter.local_date(row)}</td>
            <td>{volume(row['expected_liters'])}</td><td>{volume(row['actual_liters'])}</td>
            <td>{meter.difference(row)}<small>{esc(row['note'])}</small></td><td>{status}</td></tr>""")
    message = f'<p class="notice">{esc(notice)}</p>' if notice else ""
    return document("Watermeter", nav() + f"""<h1>Watermeter</h1>{message}<section>{form}</section>
        <h2>Meterstanden</h2><div class="scroll"><table><thead><tr><th>Datum</th>
        <th>Berekend</th><th>Meterstand</th><th>Verschil</th><th>Status</th></tr></thead>
        <tbody>{''.join(history)}</tbody></table></div>""")
