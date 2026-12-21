package nano;

public class MemoryTest {
    public static void main(String[] args) {
        Memory m=new Memory(2),other=new Memory(2);
        m.put(Memory.PAIN,2,4,10);
        assert m.cost(2,4,11)>m.cost(7,4,11);
        assert other.cost(2,4,11)==0;
        m.put(Memory.DANGER,3,4,12);
        assert m.recent(Memory.DANGER,52)>=0;
        assert m.recent(Memory.DANGER,53)<0;
        assert m.cost(2,4,611)==0;
        m.put(Memory.FOOD,1,1,614);
        assert m.recent(Memory.FOOD,615)>=0;
        m.clear();
        assert m.recent(Memory.FOOD,615)<0;
        m.put(Memory.PAIN,2,4,700);
        m.put(Memory.PAIN,5,4,701);
        m.put(Memory.PAIN,8,4,702);
        assert m.cost(2,4,703)<.2;
        System.out.println("Memory isolation, decay, eviction and reset OK");
    }
}
