package nano;

import java.util.UUID;
import com.google.gson.Gson;

// The same JSON shape is used on live entities and in the rebirth queue.
public class MindSaveTest {
    public static void main(String[] args){
        var json=new Gson();
        String legacy="""
            {"species":"cow","lineage":"00000000-0000-0000-0000-000000000001",
             "life":3,"temperament":443322,"injuries":2,"heat":1,"falls":0,"attacks":1,
             "dimension":"minecraft:overworld","x":3.5,"z":1.5,"when":100,"trace":0.5}
            """;
        var a=json.fromJson(legacy,Mind.class);
        assert a.parents()==null && a.life()==3 && a.injuries()==2 && a.trace()==.5f;
        assert a.equals(json.fromJson(json.toJson(a),Mind.class));
        var b=Mind.initial("cow",new UUID(0,2));
        assert !a.related(b);
        var child=Mind.offspring(a,b,new UUID(0,3)).hurt("fall","minecraft:overworld",3,4,150);
        var restored=json.fromJson(json.toJson(child),Mind.class);
        assert restored.equals(child);
        var reborn=restored.successor(200);
        assert reborn.life()==2 && reborn.related(a) && reborn.related(b);
        assert reborn.related(Mind.offspring(b,a,new UUID(0,4)));

        String twoParents="""
            {"species":"cow","lineage":"00000000-0000-0000-0000-000000000005","life":1,
             "dimension":"","parents":{"a":"00000000-0000-0000-0000-000000000001",
                                       "b":"00000000-0000-0000-0000-000000000002"}}
            """;
        var sibling=json.fromJson(twoParents,Mind.class);
        assert sibling.parents().equals(new Mind.Parents(a.lineage(),b.lineage()));
        assert sibling.related(reborn) && a.related(sibling) && sibling.related(b);
        var other=Mind.initial("cow",new UUID(0,6));
        var grandchild=Mind.offspring(other,sibling,new UUID(0,7));
        var loaded=json.fromJson(json.toJson(grandchild),Mind.class);
        assert loaded.equals(grandchild) && loaded.related(a) && loaded.related(b);
        assert reborn.related(loaded) && loaded.successor(300).related(reborn);

        String oneParent="""
            {"species":"slime","lineage":"00000000-0000-0000-0000-000000000008","life":1,
             "dimension":"","parents":{"a":"00000000-0000-0000-0000-000000000009"}}
            """;
        var split=json.fromJson(oneParent,Mind.class);
        var root=Mind.initial("slime",new UUID(0,9));
        assert split.related(root) && !split.related(sibling);
        var small=split.split(new UUID(0,10));
        var saved=json.toJson(small);
        assert json.fromJson(saved,Mind.class).related(root);
        for(int i=11;i<=100;i++)small=small.split(new UUID(0,i));
        assert !small.related(root) && json.toJson(small).length()==saved.length();
        System.out.println("Legacy mind saves and bounded two-generation lineage round-trip OK");
    }
}
