package android.content;

import java.util.HashMap;
import java.util.Map;

public class Context {
    public final Map<Class<?>, Object> services = new HashMap<>();

    public <T> T getSystemService(Class<T> type) {
        return type.cast(services.get(type));
    }
}
