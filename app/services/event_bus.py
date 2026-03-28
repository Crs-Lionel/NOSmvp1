from app.services.queue_provider import get_queue_provider


def _provider():
    return get_queue_provider()


def _publish(queue_name, event):
    _provider().publish(queue_name, event)


def _consume(queue_name):
    return _provider().consume(queue_name)


def _reserve(queue_name):
    return _provider().reserve(queue_name)


def _ack(queue_name, msg_id):
    return _provider().ack(queue_name, msg_id)

# ---------- RAW ----------

def publish_raw(event):
    _publish("raw", event)


def publish_event(event):
    publish_raw(event)

def consume_raw():
    return _consume("raw")


def reserve_raw():
    return _reserve("raw")


def ack_raw(msg_id):
    return _ack("raw", msg_id)


# ---------- CLEAN ----------

def publish_clean(event):
    _publish("clean", event)

def consume_clean():
    return _consume("clean")


def reserve_clean():
    return _reserve("clean")


def ack_clean(msg_id):
    return _ack("clean", msg_id)


# ---------- FILTER ----------

def publish_filter(event):
    _publish("filter", event)

def consume_filter():
    return _consume("filter")


def reserve_filter():
    return _reserve("filter")


def ack_filter(msg_id):
    return _ack("filter", msg_id)


def clear_all_queues():
    _provider().clear()


def publish_dead_letter(event):
    _publish("dead_letter", event)
