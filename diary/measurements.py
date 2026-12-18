"""Подготовка наблюдений веса для страницы измерений и PDF."""

from django.utils.formats import number_format


def daily_weights(measurements):
    # Измерения отсортированы от новых к старым. Для графика берём последнее за день.
    daily = {}
    for measurement in measurements:
        if measurement.weight_kg is not None:
            daily.setdefault(measurement.date, measurement.weight_kg)
    return sorted(daily.items())


def weight_trend(measurements):
    daily = daily_weights(measurements)
    if not daily:
        return {'points': []}

    first_date, first_weight = daily[0]
    last_date, last_weight = daily[-1]
    delta = last_weight - first_weight
    sign = '+' if delta > 0 else '−' if delta < 0 else ''
    return {
        'points': [
            {
                'days': (day - first_date).days,
                'date': day.strftime('%d.%m.%Y'),
                'weight': float(weight),
            }
            for day, weight in daily
        ],
        'last_weight': last_weight,
        'last_date': last_date,
        'change': sign + number_format(abs(delta), decimal_pos=2),
    }
