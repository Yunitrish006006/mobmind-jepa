package nano;

import com.google.gson.Gson;
import java.lang.instrument.Instrumentation;
import java.lang.reflect.Field;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.util.IdentityHashMap;

// Test JVM only. Measure the incremental retained data, excluding global enum singletons.
public class PlacesSize {
    private static Instrumentation agent;
    public static void premain(String options,Instrumentation instrumentation){agent=instrumentation;}

    static long bytes(Object value,IdentityHashMap<Object,Boolean> seen) throws Exception {
        if(value==null || value instanceof Enum<?> || seen.put(value,true)!=null)return 0;
        long size=agent.getObjectSize(value);
        if(value instanceof Object[] array){
            for(Object e:array)size+=bytes(e,seen);
        }else if(!value.getClass().isArray()){
            for(Class<?> type=value.getClass();type!=null;type=type.getSuperclass()){
                for(Field f:type.getDeclaredFields()){
                    if(Modifier.isStatic(f.getModifiers()) || f.getType().isPrimitive())continue;
                    f.setAccessible(true);
                    size+=bytes(f.get(value),seen);
                }
            }
        }
        return size;
    }
    public static void main(String[] args)throws Exception {
        Places history=Places.EMPTY;
        for(int i=0;i<Places.LIMIT;i++)history=history.recordVisit(
            i%2==0?Places.Kind.FOOD:Places.Kind.HURT,"minecraft:overworld",
            29000000+i*4,190,-29000000,120000000L+i,Places.Mode.ADAPTIVE);
        Gson gson=new Gson();
        String json=gson.toJson(history);
        Places restored=gson.fromJson(json,Places.class);
        assert restored.equals(history);
        long heap=bytes(restored,new IdentityHashMap<>());
        int encoded=json.getBytes(StandardCharsets.UTF_8).length;
        System.out.println("Full history: "+heap+" retained bytes, "+encoded+" UTF-8 payload bytes");
        assert heap<=4096 && encoded<=4096;
    }
}
