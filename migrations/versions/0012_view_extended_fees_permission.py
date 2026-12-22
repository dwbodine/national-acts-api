"""Add Events VIP confirmation fields and the Partner Admin role."""

from alembic import op

revision = "0012_view_extended_fees_permission"
down_revision = "0011_stripe_is_reconciled"
branch_labels = None
depends_on = None


def replace_event_details_view(include_vip_fields):
    """Replace EventDetails with the current Events projection."""
    vip_fields = (
        """Events.DisableVipConfirm AS DisableVipConfirm,
               Events.VipConfirmText AS VipConfirmText,
               Events.VipAutoDisableTime AS VipAutoDisableTime,
               """
        if include_vip_fields
        else ""
    )
    op.execute(f"""
        CREATE OR REPLACE SQL SECURITY INVOKER VIEW EventDetails AS
        SELECT Sellers.SellerId AS SellerId,
               Sellers.Name AS SellerName,
               Sellers.SellerTypeId AS SellerType,
               Events.EventId AS EventId,
               TicketSocketEvents.Id AS TicketSocketEventId,
               COALESCE(Events.EventDate, TicketSocketEvents.EventDate) AS EventDate,
               TicketSocketEvents.SellerEventCategoryId AS SellerEventCategoryId,
               COALESCE(SellerEventCategory.IsVisibleOnSite, 1) AS IsVisibleOnSite,
               COALESCE(SellerEventCategory.IsVisibleOnPortal, 1) AS IsVisibleOnPortal,
               COALESCE(SellerEventCategory.SellerRatePercent, 0.0) AS SellerRatePercent,
               TicketSocketEvents.IsVip AS IsVip,
               Events.EventTime AS EventTime,
               Events.MeetAndGreetTime AS MeetAndGreetTime,
               Events.DoorsOpenTime AS DoorsOpenTime,
               COALESCE(Events.Title, TicketSocketEvents.Title) AS Title,
               COALESCE(Venues.Venue, TicketSocketEvents.Venue) AS Venue,
               COALESCE(Venues.Address, TicketSocketEvents.Address) AS Address,
               COALESCE(Venues.City, TicketSocketEvents.City) AS City,
               COALESCE(Venues.State, TicketSocketEvents.State) AS State,
               COALESCE(Venues.Zip, TicketSocketEvents.Zip) AS Zip,
               COALESCE(Country.CountryName, TicketSocketEvents.Country) AS Country,
               Venues.TimeZone AS TimeZone,
               Country.CountryId AS CountryId,
               Country.CountryCode AS CountryCode,
               COALESCE(Events.EmailSentToVips, 0) AS EmailSentToVips,
               COALESCE(Events.TextSentToVips, 0) AS TextSentToVips,
               COALESCE(Events.ListSentToBand, 0) AS ListSentToBand,
               Events.ListSentTime AS ListSentTime,
               COALESCE(Events.ListSentNumVips, 0) AS ListSentNumVips,
               Events.CheckInLocation AS CheckInLocation,
               Events.CheckInNotes AS CheckInNotes,
               Events.AnnounceDate AS AnnounceDate,
               Events.IsAddedToBandsInTown AS IsAddedToBandsInTown,
               Events.URL AS ExternalUrl,
               Events.Thumbnail AS ExternalThumbnail,
               Events.VenueId AS VenueId,
               Events.DisableLinkButton AS DisableLinkButton,
               Events.DisableLinkReason AS DisableLinkReason,
               Events.ExternalVipLink AS ExternalVipLink,
               Events.DisableVipLinkButton AS DisableVipLinkButton,
               Events.DisableVipLinkReason AS DisableVipLinkReason,
               Events.IsActive AS IsActive,
               Events.IsDeleted AS IsDeleted,
               Events.IsHidden AS IsHidden,
               Events.IsCancelled AS IsCancelled,
               Events.CancelledDate AS CancelledDate,
               Events.ExcludeFromDashboard AS ExcludeFromDashboard,
               Events.EventNote AS EventNote,
               {vip_fields}
               TicketSocketEvents.EventId AS TicketSocketNativeEventId,
               TicketSocketEvents.URL AS URL,
               TicketSocketEvents.Thumbnail AS Thumbnail,
               Tour.AnnounceDate AS TourAnnounceDate,
               COALESCE(Tour.IsActive, 0) AS IsTourActive,
               COALESCE(TicketSocketEvents.IsSoldOut, 0) AS IsSoldOut,
               TicketPartnerEvents.TicketPartnerId AS TicketPartnerId,
               TicketPartnerEvents.TicketPartnerEventId AS TicketPartnerEventId,
               TicketSocketEvents.LastUpdate AS LastUpdate
        FROM Events
        JOIN Sellers ON Sellers.SellerId = Events.SellerId
        JOIN TicketPartnerEvents
            ON TicketPartnerEvents.EventId = Events.EventId
        LEFT JOIN TicketSocketEvents
            ON TicketSocketEvents.Id = TicketPartnerEvents.PartnerEventId
            AND TicketPartnerEvents.TicketPartnerId = 2
        LEFT JOIN SellerEventCategory
            ON SellerEventCategory.SellerEventCategoryId = TicketSocketEvents.SellerEventCategoryId
        LEFT JOIN Venues ON Venues.VenueID = Events.VenueId
        LEFT JOIN Country ON Country.CountryId = Venues.CountryId
        LEFT JOIN TourEvent ON TourEvent.EventId = Events.EventId
        LEFT JOIN Tour ON Tour.TourId = TourEvent.TourId
    """)


def upgrade():
    """Add VIP confirmation fields and insert the View Extended Fees permission."""
    op.execute("""ALTER TABLE Events
        ADD COLUMN DisableVipConfirm TINYINT NOT NULL DEFAULT 0,
        ADD COLUMN VipConfirmText TEXT NULL,
        ADD COLUMN VipAutoDisableTime TIMESTAMP NULL""")
    replace_event_details_view(include_vip_fields=True)
    op.execute("""INSERT INTO Permissions (PermissionId, PermissionName)
        VALUES (16, 'View Extended Fees')""")
    op.execute("""INSERT INTO Roles (RoleName)
        VALUES ('Partner Admin')""")
    op.execute("""INSERT INTO RolePermissions (RoleId, PermissionId)
        SELECT DISTINCT partner.RoleId, permissions.PermissionId
        FROM Roles AS partner
        CROSS JOIN Permissions AS permissions
        -- Fresh databases have no seed permissions. Only grant existing IDs.
        WHERE (permissions.PermissionId IN (4, 5)
            OR permissions.PermissionId IN (
                SELECT PermissionId FROM RolePermissions WHERE RoleId = 2
            ))
        AND partner.RoleName = 'Partner Admin'""")


def downgrade():
    """Remove VIP confirmation fields, the Partner Admin role, and permission."""
    op.execute("""DELETE FROM RolePermissions
        WHERE RoleId IN (
            SELECT RoleId FROM Roles WHERE RoleName = 'Partner Admin'
        )""")
    replace_event_details_view(include_vip_fields=False)
    op.execute("""ALTER TABLE Events
        DROP COLUMN DisableVipConfirm,
        DROP COLUMN VipConfirmText,
        DROP COLUMN VipAutoDisableTime""")
    op.execute("""DELETE FROM Roles
        WHERE RoleName = 'Partner Admin'""")
    op.execute("""DELETE FROM Permissions
        WHERE PermissionId = 16 AND PermissionName = 'View Extended Fees'""")
