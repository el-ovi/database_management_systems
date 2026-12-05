import importlib
import os
import threading

import config
import db
import mdns
import router
import scheduler
import server

# Модули с обработчиками /api/. Каждый регистрирует свои маршруты при импорте.
# Список дополняется по мере появления файлов.
API_MODULES = ["api_auth", "api_public", "api_booking", "api_institution", "api_staff",
               "api_rooms", "api_shift", "api_reports", "api_my", "api_notifications", "api_poll"]

for _name in API_MODULES:
    importlib.import_module(_name)


@router.route("GET", "/api/ping")
def ping(req):
    return {"ok": True, "service": "Coworking"}


def main():
    os.makedirs(config.UPLOAD_DIR, exist_ok=True)

    db.init_pool()
    db.apply_schema()
    print("База данных готова.")

    mdns.start()
    scheduler.start()

    httpd = server.create_server()
    threading.Thread(target=httpd.serve_forever, name="http", daemon=True).start()
    print(f"HTTP-сервер запущен на порту {config.PORT}.")

    try:
        # Главный поток просто ждёт Ctrl+C
        threading.Event().wait()
    except KeyboardInterrupt:
        print("\nОстановка сервера...")
    finally:
        scheduler.stop()
        mdns.stop()
        httpd.shutdown()
        httpd.server_close()
        db.close_pool()


if __name__ == "__main__":
    main()
