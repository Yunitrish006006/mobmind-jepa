package nano;

public final class FoodSearchTest {
    private static void noGlances(FoodSearch search){
        for(int i=0;i<5;i++)assert search.glance(i)==0;
    }

    private static void sweep(float yaw,int first){
        var search=new FoodSearch();
        noGlances(search);
        search.observe(true,yaw);
        assert search.glance(1)==-120 && search.glance(3)==120;
        for(int i:new int[]{0,2,4})assert search.glance(i)==0;
        float turn=search.glance(first);
        float actual=(float)Math.IEEEremainder(yaw+turn,360);
        search.observe(true,actual);
        assert search.glance(3)==turn;
        for(int i:new int[]{0,1,2,4})assert search.glance(i)==0;

        // The three 120-degree arcs span the horizon in either order.
        // Only some directions within each arc are sampled at runtime.
        for(int angle=-180;angle<=180;angle++){
            double second=Math.IEEEremainder(angle-turn,360);
            double third=Math.IEEEremainder(second-search.glance(3),360);
            assert Math.abs(angle)<=60 || Math.abs(second)<=60 || Math.abs(third)<=60;
        }
        for(int step=0;step<6;step++){
            search.observe(true,yaw);
            noGlances(search);
        }
        search.observe(true,yaw);
        assert search.glance(1)==-120;
    }

    public static void main(String[] args){
        assert FoodSearch.ENABLED=="on".equals(System.getProperty("jepa.foodSearch"));
        for(float yaw:new float[]{0,45.5f,179,-179,735,-905}){
            sweep(yaw,1);
            sweep(yaw,3);
        }
        var search=new FoodSearch();
        search.observe(true,170);
        search.observe(true,-150); // moved +40 instead of looking +120
        assert search.glance(3)==-160;
        search.observe(false,-150);
        noGlances(search);
        search.observe(true,-150);
        assert search.glance(1)==-120;
        search.observe(true,170);
        assert search.glance(3)==160;
        search.reset();
        noGlances(search);
        System.out.println("Food search arcs, interruptions and cadence OK");
    }
}
