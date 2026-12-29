package nano;

import java.util.EnumSet;
import java.util.Locale;
import java.util.Set;

// Startup policy, independent of the tour datapack and of the AI controller.
record HudOptions(Access access,Set<Field> fields) {
    enum Access { ALL, ADMIN, OFF }
    enum Field { DRIVER, ACTIVITY, HUNGER, FATIGUE, NUTRITION, LIFE, HEALTH, DIGESTION }
    static final Set<Field> FULL=Set.copyOf(EnumSet.allOf(Field.class));
    static final String BASIC="activity,hunger,fatigue,nutrition,health";

    static HudOptions parse(String access,String fields){
        Access mode=Access.valueOf(access.trim().toUpperCase(Locale.ROOT));
        if(fields.trim().equalsIgnoreCase("all"))return new HudOptions(mode,FULL);
        var enabled=EnumSet.noneOf(Field.class);
        if(!fields.isBlank())for(String key:fields.split(",",-1))
            enabled.add(Field.valueOf(key.trim().toUpperCase(Locale.ROOT)));
        return new HudOptions(mode,Set.copyOf(enabled));
    }
    static HudOptions read(){
        try{
            return parse(System.getProperty("jepa.hud","all"),System.getProperty("jepa.hud.fields",BASIC));
        }catch(IllegalArgumentException e){
            System.err.println("[JEPA] Invalid jepa.hud or jepa.hud.fields, disabling player HUD: "+e);
            return new HudOptions(Access.OFF,Set.of());
        }
    }
    boolean allows(boolean admin){return access==Access.ALL || access==Access.ADMIN && admin;}
}
