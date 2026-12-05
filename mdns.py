import socket
import threading

from zeroconf import IPVersion, ServiceInfo, Zeroconf

import config

# Опубликована ли служба и под каким IP
service_info = None
current_ip = None

_zeroconf = None
_stop = threading.Event()


def get_local_ip():
    """Определяет локальный IPv4-адрес компьютера."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 80))
        return sock.getsockname()[0]
    except OSError:
        return None
    finally:
        sock.close()


def _unpublish():
    """Снимает службу с публикации и очищает устаревшие данные."""
    global service_info, current_ip
    if service_info is not None:
        _zeroconf.unregister_service(service_info)
    service_info = None
    current_ip = None


def _publish(ip):
    global service_info, current_ip
    info = ServiceInfo(
        type_="_http._tcp.local.",
        name=config.SERVICE,
        server=config.HOST,
        port=config.PORT,
        addresses=[socket.inet_aton(ip)],
        properties={"path": "/"},
    )
    _zeroconf.register_service(info)
    service_info = info
    current_ip = ip
    print(f"IP компьютера: {ip}")
    print("Адрес сайта: http://coworking.local")


def _loop():
    failed_ip = None     # адрес, для которого публикация не удалась (сообщение печатаем один раз)
    while not _stop.is_set():
        ip = get_local_ip()
        if ip is None:
            # Сети нет: убираем старую публикацию, чтобы не светить неверный адрес
            if service_info is not None:
                _unpublish()
                print("Сеть недоступна, mDNS-имя снято с публикации.")
        elif ip != current_ip:
            _unpublish()
            try:
                _publish(ip)
                failed_ip = None
            except Exception as exc:
                # Например, такое имя службы уже занято в сети. Сайт при этом работает,
                # просто доступен по IP-адресу; публикацию имени повторим на следующем круге.
                if failed_ip != ip:
                    failed_ip = ip
                    print(f"Не удалось опубликовать имя coworking.local ({type(exc).__name__}). "
                          f"Сайт доступен по адресу http://{ip}:{config.PORT}")
        _stop.wait(config.MDNS_CHECK_SECONDS)


def start():
    """Запускает публикацию mDNS в фоновом потоке-демоне."""
    global _zeroconf
    _zeroconf = Zeroconf(ip_version=IPVersion.V4Only)
    _stop.clear()
    threading.Thread(target=_loop, name="mdns", daemon=True).start()


def stop():
    _stop.set()
    if _zeroconf is not None:
        _unpublish()
        _zeroconf.close()
